# independent-acceptance

## ADDED Requirements

### Requirement: IA1 The acceptor is somebody else
The acceptance of a piece SHALL come from a subagent that did not take part in it. That SHALL be established from its own
transcript and from git, never from a declaration: its first message is exactly the brief the tool generated, it started
after the accepted commit, or the result without one (IA14), existed, it is not a fork, nobody else wrote to it, and it changed no file of the repository.

#### Scenario: The author accepts its own work
- **GIVEN** an agent that edited a file of the piece
- **WHEN** it records a verdict
- **THEN** the record is refused and the reason names what it changed

#### Scenario: The agent that launched the author accepts
- **GIVEN** a main session, or an agent, that was already at work when the commit was made
- **WHEN** the verdict is recorded from it
- **THEN** the record is refused because it did not start from the brief after the commit

#### Scenario: An invented agent
- **GIVEN** a record that names an agent with no transcript
- **WHEN** the gate checks it
- **THEN** it is refused and the reason says that the agent does not exist

#### Scenario: The brief was dressed up
- **GIVEN** an acceptor whose first message has one more sentence than the brief
- **WHEN** the gate checks the record
- **THEN** it is refused

#### Scenario: The acceptor was coached
- **GIVEN** an acceptor that received a message from another agent before its verdict
- **WHEN** the gate checks the record
- **THEN** it is refused

#### Scenario: A fork accepts
- **GIVEN** an acceptor that inherited the conversation of whoever launched it
- **WHEN** the gate checks the record
- **THEN** it is refused

#### Scenario: An acceptor is stopped and another launched
- **GIVEN** an acceptor that registered its cases and gave no verdict, and a second one that accepts
- **WHEN** the record is shown
- **THEN** it names both, also when the first had registered nothing, because its brief shows it

#### Scenario: Nobody can be found as the author
- **GIVEN** a commit that no transcript of the machine shows being made
- **WHEN** the record is shown
- **THEN** it says that the author was not found, and the independence of the acceptor is still proven by its own transcript

### Requirement: IA2 The cases come from the order, before the tests
The acceptor SHALL register its cases before it uses anything but the acceptance command and the file of its cases. The
cases registered SHALL be the ones answered: none can be dropped or changed afterwards. Every item SHALL have at least one case where the
result works and one where something goes wrong, and an order with two or more conditions SHALL have cases that combine
them; an item without one of these SHALL say why, and the reason is kept.

#### Scenario: The acceptor looks first
- **GIVEN** an acceptor that read a file of the repository before it registered its cases
- **WHEN** the gate checks the record
- **THEN** it is refused

#### Scenario: Only the good path
- **GIVEN** an item whose cases all describe success, with no reason
- **WHEN** the cases are registered
- **THEN** they are refused and the item is named

#### Scenario: A case disappears
- **GIVEN** three registered cases
- **WHEN** the verdict answers two
- **THEN** the verdict is refused and names the missing one

#### Scenario: The author leaves out a combined case
- **GIVEN** a specification that leaves out a failure or a combination, with a reason of its author
- **WHEN** the acceptor registers its cases
- **THEN** the acceptor writes that case, or accepts the reason in its own words; the reason of the author alone leaves nothing out

### Requirement: IA3 Every item of the order is answered
The verdict SHALL have one line per item, each with a literal fragment of the order, and met, not met or not proven. Evidence
SHALL be a command run on a copy of the accepted commit, with the exit it should have and a text that came out. Every
sentence of the order SHALL be answered by an item or be declared, with a reason, not to be a requirement. The result SHALL
be computed from the lines and never be declared.

#### Scenario: Partial acceptance
- **GIVEN** an order with two sentences
- **WHEN** the verdict answers one
- **THEN** it is refused and shows the sentence left out

#### Scenario: One item is not met
- **GIVEN** a verdict with an item not met
- **WHEN** it is recorded
- **THEN** the piece is rejected and cannot be integrated

#### Scenario: Met without real use
- **GIVEN** an item said to be met whose only evidence is a test run or a file that was read
- **WHEN** it is recorded
- **THEN** it is refused because nobody used the result

#### Scenario: Evidence that never happened
- **GIVEN** an item whose evidence cites a command that is not in the acceptor's transcript, or a text that did not come out
- **WHEN** it is recorded
- **THEN** it is refused

#### Scenario: A refusal is the right result
- **GIVEN** a case that expects a command to be refused with exit 3
- **WHEN** the command ended with 3
- **THEN** it is valid evidence, and with any other exit it is not

#### Scenario: Evidence from another version
- **GIVEN** a command that ran the installed version, or that only prints the text it is cited for
- **WHEN** it is recorded
- **THEN** it is refused

#### Scenario: An instruction for agents
- **GIVEN** a change that only edits instructions
- **WHEN** its only evidence is that the text says it
- **THEN** the item is not met; it can be used by an agent, or stay pending with a deadline

#### Scenario: Documentation for people
- **GIVEN** an item that asks to explain something in a document for people
- **WHEN** the acceptor follows its steps, or compares what it says with what the product answers
- **THEN** that is its evidence, and the first figure is «not applicable» for that item only

### Requirement: IA4 The record belongs to one commit
A record SHALL be bound to a full commit. A later commit SHALL not be covered by it, except one that only does the
bookkeeping of the change: ticks in its `tasks.md`, the state column of its `VERIFY.md`, its `RUN-LOOP.md`, or its move to
the archive. Files identical to those of a commit already accepted SHALL need no new acceptance. Undoing an incident MAY
return to a commit that was only integrated, and SHALL be recorded with its reason.

#### Scenario: A later commit
- **GIVEN** an accepted commit and one more commit that changes a product file
- **WHEN** the branch is integrated
- **THEN** it is refused and names the commit that nobody accepted

#### Scenario: Ticks after the acceptance
- **GIVEN** an accepted commit and one more that only ticks tasks of the change
- **WHEN** the branch is integrated
- **THEN** it goes ahead

#### Scenario: A task is rewritten under cover of a tick
- **GIVEN** an accepted commit and one more that changes the text of a task
- **WHEN** the branch is integrated
- **THEN** it is refused

#### Scenario: Rejected, repaired and accepted
- **GIVEN** a rejected commit, a repair in a new commit and a new acceptance by another agent
- **WHEN** the branch is integrated
- **THEN** it goes ahead, and the rejection stays in the register

#### Scenario: A record edited by hand
- **GIVEN** a stored record whose content is not the one the acceptor's own command printed
- **WHEN** the gate checks it
- **THEN** it is refused as altered

#### Scenario: A revert in an incident
- **GIVEN** a commit that returns the files to those of an integrated commit, recorded as the undoing of an incident
- **WHEN** it is pushed
- **THEN** it goes ahead, and the order of the work undone is open again

#### Scenario: Integrated once and never accepted
- **GIVEN** a commit with the files of an earlier one that was integrated without acceptance, and no incident recorded
- **WHEN** it is integrated
- **THEN** it needs its acceptance

### Requirement: IA5 Two critics try to refute the verdict
For a feature, and for any order that was rejected or that he had to give again, two critics SHALL each register their own
cases from the order before they can see the verdict, and then SHALL try to prove it wrong with commands of their own. Their
independence SHALL be proven like that of the acceptor (IA1). When the three agree, that is the verdict; when they do not,
they discuss it (IA13).

#### Scenario: A critic finds a fault
- **GIVEN** an acceptor that accepts and one critic that shows a case that fails
- **WHEN** the verdict is computed
- **THEN** nothing is accepted yet: the discussion is opened with that case

#### Scenario: A critic that only agrees
- **GIVEN** a critic that ran nothing on the commit
- **WHEN** it records that it agrees
- **THEN** it is refused: it has to say what it tried and show it

#### Scenario: A critic that saw the verdict first
- **GIVEN** a critic that read the verdict, in the record or in a message, before it registered its cases
- **WHEN** the gate checks it
- **THEN** it does not count

#### Scenario: One critic is missing
- **GIVEN** a feature with an acceptor and one critic
- **WHEN** the gate checks it
- **THEN** it is not accepted, and what is missing is named

#### Scenario: A small fix that came back
- **GIVEN** a small fix whose first acceptance was rejected, or whose order he repeats
- **WHEN** it is offered again
- **THEN** it needs the two critics too

### Requirement: IA6 One that hangs is replaced once
An acceptor or a critic that has not answered in its time MAY be replaced once, with a reason. When the second one does not
answer either, the supervisor SHALL launch a new set of three, and SHALL NOT accept the piece by itself. What the first ones
left SHALL stay in the record and in every listing. A rejection SHALL be answered with other work, never with other agents.

#### Scenario: A second change
- **GIVEN** a piece whose acceptor was already replaced
- **WHEN** a third one is asked for on the same work
- **THEN** it is refused, and the supervisor is asked for a new set of three

#### Scenario: The supervisor is tired of waiting
- **GIVEN** a piece whose acceptor and its replacement did not answer
- **WHEN** the supervisor records a verdict, or edits the state of the order
- **THEN** it is refused: it can only launch other three

#### Scenario: Replaced without a reason
- **WHEN** another acceptor is asked for while one has not answered, and no reason is given
- **THEN** it is refused

### Requirement: IA7 A small fix has one short check, afterwards
The commit and the integration of a small fix SHALL NOT wait for its acceptance. The integration SHALL ask for it by itself,
with a limit of time, after which it is raised. One acceptor, that took no part, SHALL see the result work, item by item and
without the figures, and SHALL look for the red run (`test-strength`, TS1). Until it accepts, the order SHALL stay open and
SHALL NOT be told as done, archived or released over.

#### Scenario: A small fix is integrated
- **GIVEN** a branch voted as a small fix, without acceptance
- **WHEN** it is integrated
- **THEN** it goes ahead and its order comes out as open, waiting for its check

#### Scenario: Nobody asks for the check
- **GIVEN** a small fix integrated, and a session that ends without asking for its check
- **WHEN** the limit of time passes
- **THEN** it is raised as pending work, with the command that launches the acceptor, until it has a verdict

#### Scenario: The short check rejects it
- **GIVEN** a small fix already integrated
- **WHEN** its acceptor rejects it
- **THEN** the order is raised at once as pending work, and the next attempt needs the two critics

#### Scenario: Behaviour without its failing test
- **GIVEN** a small fix whose voters said that it changes behaviour (RV9), without a red run from before its code
- **WHEN** its acceptor accepts it
- **THEN** the verdict is refused; what the author says about it does not count

#### Scenario: A feature called small
- **GIVEN** a branch whose vote is of another piece, or that grew past the limit
- **WHEN** it is integrated
- **THEN** it is refused like a feature

### Requirement: IA8 Work closes only when it was accepted
In a supervised project, whatever moves an integration branch or archives a change SHALL be refused while a commit it brings
is covered by no valid acceptance and by no vote for a small fix, whoever asks, the supervisor included. Commits already published on an integration
branch, or older than the installation, are not brought by anybody. A check that fails or does not end in time SHALL refuse
and say why. Movements that could not be read before SHALL be found after and raised as pending work.

#### Scenario: A branch without acceptance
- **GIVEN** a feature branch with one commit and no record
- **WHEN** the supervisor merges it through `integrate`, or a session merges it by hand
- **THEN** it is refused, with the commit and the command that asks for an acceptance

#### Scenario: The supervisor's own commit
- **GIVEN** a commit the supervisor made on the integration branch
- **WHEN** it is pushed
- **THEN** it needs an acceptance like any other

#### Scenario: A clean merge commit
- **GIVEN** a merge commit identical to the automatic merge of two accepted parents
- **WHEN** it is pushed
- **THEN** it goes ahead; one with hand-made changes does not

#### Scenario: Everyday work
- **GIVEN** a merge of the integration branch into a feature branch, or a push of a feature branch
- **WHEN** it runs
- **THEN** nothing is asked

#### Scenario: A paused project
- **GIVEN** a paused project whose owner orders one delivery
- **WHEN** it is integrated
- **THEN** the same acceptance is needed: a pause exempts nothing

#### Scenario: An excluded project
- **GIVEN** a project whose exclusion its owner approved
- **WHEN** it is integrated
- **THEN** it goes ahead and the line says that the project is excluded; without that approval the exclusion does not count

#### Scenario: Other ways to move the branch
- **WHEN** a session merges a pull request, turns on its automatic merge, pushes another branch onto the integration one, or
  moves it with `branch -f`, `reset` or `update-ref`
- **THEN** it is refused like a merge

#### Scenario: A script that merges
- **GIVEN** `integrate` with a program that cannot be read
- **WHEN** it leaves unaccepted commits on an integration branch
- **THEN** `integrate` ends with an error, and the commits come out as pending work until they are accepted

#### Scenario: Bringing what others published
- **GIVEN** published commits of another machine, without a record here
- **WHEN** they are pulled, or one integration branch is merged into another
- **THEN** it goes ahead

#### Scenario: The check fails
- **GIVEN** a check that raises an error, or that takes longer than its time
- **WHEN** a session merges
- **THEN** the merge is refused with the reason, and commands that close nothing still pass

#### Scenario: Letting the supervision go
- **GIVEN** unaccepted commits on the integration branch
- **WHEN** the supervision is released
- **THEN** it is refused; forced, the reason is kept and the commits are raised to the next supervision

#### Scenario: Ticks close nothing
- **GIVEN** a change with every task ticked and no acceptance
- **WHEN** the supervisor's heartbeat or the pending work is listed
- **THEN** the change is still open, for lack of an acceptance

#### Scenario: Published to avoid the check
- **GIVEN** commits made on this machine, merged and pushed by a program that could not be read
- **WHEN** the integration branches are looked at
- **THEN** they are still pending an acceptance, although they are published

### Requirement: IA9 The exemption is narrow and counted
A trivial change SHALL be exempt only by a recorded declaration with a reason, for few lines, in files that are neither
code, configuration, tests nor instructions for agents, outside an OpenSpec change, and a limited number of times a week.
The limits SHALL apply to everything exempt that is integrated together.

#### Scenario: Code declared trivial
- **GIVEN** a one-line change in a script
- **WHEN** the exemption is asked for
- **THEN** it is refused

#### Scenario: One change cut in pieces
- **GIVEN** three exempt commits that together pass the limit of lines
- **WHEN** they are integrated together
- **THEN** it is refused

#### Scenario: Too many
- **GIVEN** the weekly number already used
- **WHEN** one more is asked for
- **THEN** it is refused with the count

### Requirement: IA10 The order is his, or says that it is not
The order SHALL be compared with what the developer typed, and the whole message where it was found SHALL be kept, so that
what is left out has to be declared. One that is not found SHALL be recorded as a task given by an
agent, and the record, the brief and the listings SHALL say so.

#### Scenario: Words he never wrote
- **GIVEN** a text given as his that is in no message of his
- **WHEN** an acceptance is asked for
- **THEN** it is refused as his order, and may be asked for as a task

#### Scenario: Half an order
- **GIVEN** a message of his with three sentences and a request that quotes one
- **WHEN** the acceptance is asked for
- **THEN** the acceptor receives the three

#### Scenario: An order turned into a task
- **GIVEN** a piece that already has an order of his on record
- **WHEN** it is asked for again as a task
- **THEN** it is refused

#### Scenario: The order that was voted
- **GIVEN** a piece with a vote on a message of his, and two later messages of his about it
- **WHEN** the acceptance is asked for, as an order or as a task
- **THEN** the acceptor receives the three messages, and «as a task» is refused

#### Scenario: He says it on a call
- **GIVEN** a message spoken on a voice call, that the voice assistant passed to the session
- **WHEN** the acceptance is asked for with words of it
- **THEN** it is his order, like a typed one, and the record says that speech recognition wrote it down

#### Scenario: The order was given in another session
- **GIVEN** a piece asked for as a task in a session that got its brief from another one
- **WHEN** the program finds the message of his that the brief answers to
- **THEN** the acceptor receives that message; when none is found the record says «no order of his found», and the ledger shows it

#### Scenario: The developer said what it is
- **GIVEN** a piece without a vote, because he typed that it is a small fix
- **WHEN** the acceptance is asked for as a task
- **THEN** it is refused: the message where he said it, and the order it answers to, reach the acceptor

### Requirement: IA11 Every level has somebody who checks it
Each level SHALL answer to another one: the order to the supervisor, the supervisor's split to the acceptor through the
literal order, the implementer to the acceptor, the acceptor to the gate, and the supervisor's own work to an acceptor like
any other. One acceptor SHALL serve one ordered piece, not each of its small tasks.

#### Scenario: An order nobody asked to accept
- **GIVEN** commits on a branch and no request
- **WHEN** they are integrated
- **THEN** the gate refuses: silence is never an acceptance

#### Scenario: A rejected commit is offered to another acceptor
- **GIVEN** a commit rejected by one acceptor
- **WHEN** another acceptance is asked for it, or for an empty commit on top with the same files
- **THEN** it is refused: only a change in the files opens a new one

### Requirement: IA12 The record says what was not proven
Every record and every listing SHALL say what stays unproven: figures not measured or taken from a sample, items pending,
survivors, authors that could not be found, orders that were not found. An item not proven SHALL say what was tried to prove
it. No text of this control SHALL state that tests guarantee the absence of faults.

#### Scenario: A sample of faults
- **GIVEN** a measure that injected 120 of 900 possible faults
- **WHEN** the record is shown
- **THEN** it says 120 of 900 next to the percentage

#### Scenario: Nothing was tried
- **GIVEN** an item marked as not proven, with no command of the acceptor about it
- **WHEN** the verdict is recorded
- **THEN** it is refused: first it is tried, and then it is said what stopped it

### Requirement: IA13 When they disagree they discuss it once
When the acceptor and the critics do not agree, each SHALL receive once, from the program, the reasons and the evidence of
the others, and SHALL keep or change its verdict with a command run on the result. Then the majority of the three SHALL
decide, and the one that disagrees SHALL stay written with its reason. No other message SHALL reach them.

#### Scenario: A wrong objection
- **GIVEN** a critic whose case expected something the order does not ask for
- **WHEN** the acceptor answers with the words of the order and the critic changes its verdict
- **THEN** the piece is accepted by the three, and the exchange is in the record

#### Scenario: One keeps its objection
- **GIVEN** a discussion after which two accept and one does not
- **WHEN** the verdict is computed
- **THEN** the piece is accepted, and every listing shows the objection and its evidence

#### Scenario: Two keep theirs
- **GIVEN** a discussion after which only one accepts
- **WHEN** the verdict is computed
- **THEN** the piece goes back to work with what was found

#### Scenario: One does not answer
- **GIVEN** a disagreement and an agent that does not answer in its time
- **WHEN** the verdict is asked for
- **THEN** there is none: it is replaced once (IA6), and the new one reads the order before the reasons

#### Scenario: The author joins in
- **GIVEN** a message of the author, or of the supervisor, to one of the three
- **WHEN** the gate checks it
- **THEN** that one does not count

### Requirement: IA14 An order without a commit is accepted against its result
An audit, an explanation, a cleaning or any order that leaves no commit SHALL be accepted against what was delivered: the
text given or the state left, and the evidence that is named. The record SHALL be tied to the order and to the digest of
that result, and to a commit only when there is one. The same agents, cases and items SHALL be asked for.

#### Scenario: An audit
- **GIVEN** an order to audit something, answered with a text that names its sources
- **WHEN** the acceptor opens those sources and does its own search
- **THEN** each point is met or not, and an invented source or a missing case is found

#### Scenario: A cleaning
- **GIVEN** an order to remove something, told as finished
- **WHEN** the acceptor looks at the state with its own commands
- **THEN** the order closes only if nothing is left that he asked to remove, and nothing else is missing

#### Scenario: The result changes afterwards
- **GIVEN** an accepted text that is corrected later
- **WHEN** the order is listed
- **THEN** the acceptance belongs to the earlier text, and the new one waits for its own

#### Scenario: Both things
- **GIVEN** an order with a change of code and an explanation
- **WHEN** only the commit is accepted
- **THEN** the order is open for the explanation
