# independent-acceptance

## ADDED Requirements

### Requirement: IA1 The acceptor is somebody else
The acceptance of a piece SHALL come from a subagent that did not take part in it. That SHALL be established from its own
transcript and from git, never from a declaration: its first message is exactly the brief the tool generated, it started
after the accepted commit existed, it is not a fork, nobody else wrote to it, and it changed no file of the repository.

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
the archive. Files identical to those of a commit already integrated SHALL need no new acceptance.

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
- **GIVEN** a commit that returns the files to those of a commit already integrated
- **WHEN** it is pushed
- **THEN** it goes ahead

### Requirement: IA5 The tests fail without the change
The changed tests SHALL be run on the product as it was before the change, and SHALL fail there; and on the accepted commit,
where they SHALL pass. The tool SHALL do it: a run told by somebody does not count. Tests that fail there because they could
not be loaded SHALL be told apart in the record.

#### Scenario: Tests that pass without the code
- **GIVEN** a change whose new tests pass on the old product
- **WHEN** the strength is measured
- **THEN** there is no red run and the piece is not accepted

#### Scenario: No changed test
- **GIVEN** a change of behaviour without a test
- **WHEN** the strength is measured
- **THEN** the reason says that no test of the change was found

#### Scenario: Same behaviour, other code
- **GIVEN** a change that the acceptor declares, with a reason, to change no behaviour
- **WHEN** the tests pass before and after it and notice the faults of the changed lines
- **THEN** no red run is needed and the record says so

### Requirement: IA6 Three figures on what changed
Strength SHALL be measured only on changed behaviour: items of the order and scenarios of the change exercised by a test
that the acceptor names for each and that notices a fault in the changed code (100 %), changed lines and branches run (95 % or more) and injected faults noticed (95 % or more). A fault that survives
SHALL be listed with a reason and answered by the acceptor.

#### Scenario: A survivor nobody explained
- **GIVEN** 97 % of the faults noticed and a survivor without a reason
- **WHEN** the verdict is recorded
- **THEN** it is refused and names the survivor

#### Scenario: Below the threshold
- **GIVEN** 94 % of the changed branches run
- **WHEN** the verdict is recorded
- **THEN** the piece is rejected, whatever the items say

#### Scenario: Code that runs as another process
- **GIVEN** a script that its test starts as a command
- **WHEN** the strength is measured in this repository
- **THEN** its lines count as run and its faults as noticed

#### Scenario: An item without a test
- **GIVEN** an item that changes executable lines, met by real use, for which no test is named
- **WHEN** the verdict is recorded
- **THEN** the first figure is below 100 % and the piece is rejected

### Requirement: IA7 No tool is never a pass, and never a silent block
A project that declares no tool SHALL be told «strength not measured» in the record, in the gate and in the register, and
SHALL be able to deliver with the rest of the acceptance. A tool that is declared and is missing, fails, does not finish or
writes a report that cannot be read SHALL stop the acceptance with its reason. The declaration and the runner SHALL be those
of the commit before the piece; a piece that declares them for the first time SHALL say so in its record.

#### Scenario: No tool declared
- **GIVEN** a project without a declaration
- **WHEN** an otherwise complete piece is integrated
- **THEN** it goes ahead and the line says that the strength was not measured

#### Scenario: The declared tool is missing or crashes
- **GIVEN** a declared command that does not exist, or that ends with an error
- **WHEN** the strength is measured
- **THEN** the piece is not accepted, and the reason gives the command and the end of its output

#### Scenario: The piece changes its own measure
- **GIVEN** a piece that deletes the declaration, or edits the runner
- **WHEN** the strength is measured
- **THEN** the ones from before the piece are used

### Requirement: IA8 Work closes only when it was accepted
In a supervised project, whatever moves an integration branch or archives a change SHALL be refused while a commit it brings
is covered by no valid acceptance, whoever asks, the supervisor included. Commits already published on an integration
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

### Requirement: IA10 A pending real-use check keeps its order open
An item that can only be proven after the delivery SHALL be recorded as pending, with the reason why it cannot be proven
now, what has to be seen and a deadline no longer than the configured one. The piece MAY then be integrated and SHALL stay
open: it is not archived, a supervision is not released over it, and every listing calls it open. The supervisor's own
pieces follow the same rule.

#### Scenario: Delivered and not yet seen in use
- **GIVEN** a piece accepted with one pending check
- **WHEN** its change is archived, or the supervisor releases the project
- **THEN** it is refused and names the check and its deadline

#### Scenario: A deadline is pushed away
- **GIVEN** a pending check
- **WHEN** a deadline beyond the limit is given, or none
- **THEN** the verdict is refused

### Requirement: IA11 The order is his, or says that it is not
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

### Requirement: IA12 Every level has somebody who checks it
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

### Requirement: IA13 The record says what was not proven
Every record and every listing SHALL say what stays unproven: figures not measured or taken from a sample, items pending,
survivors, authors that could not be found. No text of this control SHALL state that tests guarantee the absence of faults.

#### Scenario: A sample of faults
- **GIVEN** a measure that injected 120 of 900 possible faults
- **WHEN** the record is shown
- **THEN** it says 120 of 900 next to the percentage

### Requirement: IA14 A heavy measure runs where the project runs its heavy work
The measure SHALL be possible on another machine and its result SHALL come back bound to the commit. A result of another
commit, or of a run that failed, SHALL not count. The gate itself SHALL never start a measure.

#### Scenario: Measured in the cloud
- **GIVEN** a finished cloud run of the strength suite on the accepted commit
- **WHEN** the acceptor takes its result
- **THEN** the three figures and the survivors are those of the run

#### Scenario: Measured on another commit
- **GIVEN** a green run of the commit before
- **WHEN** the acceptor takes its result
- **THEN** it is refused and names both commits

### Requirement: IA15 Silence is raised
An acceptance that was asked for and got no verdict in the configured time SHALL be raised to the supervisor as pending
work, until it is answered or withdrawn with a reason. A withdrawn one SHALL accept nothing.

#### Scenario: The acceptor does not answer
- **GIVEN** a request without a verdict past its time
- **WHEN** the pending work of the project is listed
- **THEN** it comes out with the piece and how to launch another acceptor

### Requirement: IA16 The figures cannot be raised without checking
A test that notices no fault SHALL raise no figure. What the reports leave out SHALL count against: a changed file that is
missing, a changed line with a mark that excludes it, an ignored fault. A change without executable lines SHALL say «not
applicable».

#### Scenario: A test that only reads a text
- **GIVEN** a scenario whose only test reads a file and runs no changed code
- **WHEN** the strength is measured
- **THEN** the scenario is not exercised

#### Scenario: Tests without assertions
- **GIVEN** tests that call every changed line and assert nothing
- **WHEN** the strength is measured
- **THEN** none of the three figures goes up

#### Scenario: Lines hidden from the measure
- **GIVEN** a changed line marked to be left out of the coverage, or a changed file that no report names
- **WHEN** the strength is measured
- **THEN** those lines count as not run

#### Scenario: A sample too small
- **GIVEN** a report with fewer faults than the lower of 100 and a third of the changed executable lines
- **WHEN** the strength is measured
- **THEN** it is refused, unless the report says that no more are possible

### Requirement: IA17 A late check is raised until somebody proves it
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
