# steps-whoever-launches

## ADDED Requirements

### Requirement: SW1 The steps are owed by the work, not by who does it
A change to a product file by the owner of a supervision, by one of its helper sessions, or by a subagent of any of them
SHALL be judged as the same change by a session it opened: the same vote, the same signals, the same steps for a feature and
none for a small fix, the same free paths. What they commit SHALL be judged when it is integrated (SW5).

#### Scenario: A helper of the supervisor without the steps
- **GIVEN** a worktree whose new change lacks a step
- **WHEN** a subagent of the supervisor writes a source file there
- **THEN** the call is denied, names the step and tells the subagent to end and report it

#### Scenario: The supervisor itself
- **GIVEN** the same worktree
- **WHEN** the supervisor writes the file, with a file tool or from the shell
- **THEN** the call is denied, and passes once the steps are done

#### Scenario: A helper session
- **GIVEN** the same worktree
- **WHEN** the questions, closing or reports session of the project writes the file
- **THEN** the call is denied

### Requirement: SW2 Each checkout answers for itself
For those callers the role, the change and what was released SHALL be kept by checkout. What is declared for one checkout
SHALL NOT free another. A small fix by vote SHALL last while its piece is open; one by his word, until another order of his
for that checkout; both end with another branch. A checkout SHALL hold one change at a time.

#### Scenario: Two helpers at once
- **GIVEN** two worktrees, one with its steps and one without
- **WHEN** a subagent of the supervisor writes in each
- **THEN** the first passes, the second is denied, and the first still passes afterwards

#### Scenario: A small fix
- **GIVEN** a worktree without a signal of a feature, and an order voted as a small fix for it
- **WHEN** the subagents of the supervisor work
- **THEN** they can change the product there without steps, and in no other checkout

#### Scenario: An old support
- **GIVEN** a small fix of the main checkout, accepted or on another branch
- **WHEN** something else is written there
- **THEN** it is held until the new piece has its role

#### Scenario: He writes about another thing
- **GIVEN** a helper at work in a voted fix
- **WHEN** the developer sends the supervisor a message about something else
- **THEN** the helper goes on, and the new message waits for its own role

#### Scenario: Two changes in one checkout
- **GIVEN** a checkout with a change in hand
- **WHEN** a second one is started there
- **THEN** it is refused, and the text gives the command that makes another worktree

### Requirement: SW3 The supervisor does not free itself
The owner of a supervision SHALL NOT turn into support a checkout that a signal makes a feature. Only words of the developer
of a moment ago, or a vote (`feature-or-fix-by-vote`) when the signal is the name of the branch, SHALL do it. A subagent SHALL declare nothing.

#### Scenario: A feature called a fix
- **GIVEN** a worktree with a new change without steps
- **WHEN** the supervisor declares support for it
- **THEN** it is refused, and a subagent of the supervisor is still held there

#### Scenario: Through the name of a helper
- **GIVEN** the same worktree
- **WHEN** the supervisor declares support with `--session` of its questions, closing or reports session
- **THEN** it is refused in the same way

#### Scenario: A subagent declares it
- **WHEN** a subagent declares a role
- **THEN** it is refused, and told to end and report it

#### Scenario: He says it on a call
- **GIVEN** the developer, on a voice call, says that the work is a small fix
- **WHEN** the supervisor quotes him
- **THEN** it counts like a typed word

### Requirement: SW4 Coordinating needs no steps
Reading, testing, launching agents, writing under `openspec/changes/` and every `supervisor-lock` command but the ones that
declare a small fix or integrate SHALL be asked nothing of the supervisor.

#### Scenario: A supervisor that only coordinates
- **WHEN** it reads, lists sessions, launches a subagent or writes a proposal
- **THEN** no call is held and no role is asked for

### Requirement: SW5 A change without its three steps is not integrated
`supervisor-lock integrate` SHALL refuse, before it starts the command, to bring product files of a feature when one of its
three steps, `run-spec` included, is not done in what arrives, and SHALL name what is missing. A branch with neither a change
nor a vote for a small fix SHALL be refused too. What was already on an integration branch, published, or older than the
control SHALL pass. What it cannot read before SHALL be looked at after. A git that fails SHALL refuse.

#### Scenario: A branch with a bare change
- **GIVEN** a branch with product files and a change that only has its proposal
- **WHEN** the supervisor merges it through `integrate`
- **THEN** nothing is merged and the text names the change and the missing steps

#### Scenario: Prepared, reviewed and coded without run-spec
- **GIVEN** a change whose first two steps are done and whose code was written with no load of `run-spec`
- **WHEN** it is integrated
- **THEN** it is refused and names the third step; editing the product was not held for it

#### Scenario: The files were written in the worktree and not committed
- **GIVEN** a change whose review exists on disk but not in the commit
- **WHEN** the branch is integrated
- **THEN** it is refused: only what arrives counts; where the project keeps its changes out of git, the files of the worktree count and the line says so

#### Scenario: A feature branch without a change
- **GIVEN** a branch with product files, no OpenSpec change and no vote for a small fix
- **WHEN** it is integrated
- **THEN** it is refused: this is how the work of a run without a conversation is found

#### Scenario: A project without OpenSpec
- **GIVEN** a project that has no `openspec/` folder, and a feature
- **WHEN** it is integrated
- **THEN** no step is asked, the line says that there are none here, and its acceptance is still needed

#### Scenario: Archived on the way
- **GIVEN** a branch that adds a bare change and archives it
- **WHEN** it is integrated with its product files
- **THEN** it is refused

#### Scenario: Only a proposal
- **GIVEN** a branch that only brings files under `openspec/changes/`
- **WHEN** it is integrated
- **THEN** its missing steps do not stop it

#### Scenario: One integration branch into another
- **GIVEN** commits that already are on an integration branch, or that another machine published
- **WHEN** they are merged into the next one, or pulled
- **THEN** nothing is asked

#### Scenario: A script, a squash, a pull request
- **GIVEN** `integrate` with a command whose commits cannot be read
- **WHEN** it runs without `--bringing <ref>`
- **THEN** it is refused and asks for that; if what arrives is other than what was said, `integrate` ends with an error and names it

### Requirement: SW6 Nothing is loosened for the sessions of a supervisor
This change SHALL free no session that a supervisor opened, and none of its subagents, of a step it owes today. SW5 and SW7
to SW9 SHALL ask more of every session, also of those: files that counted by existing count no more. Who says that a piece
is a small fix is changed by `feature-or-fix-by-vote`, not here.

#### Scenario: The tests that exist
- **WHEN** the tests of `supervised-session-roles` run
- **THEN** what was held is still held; the ones that change are listed: the exemption of who coordinates, support given by one alone, and steps proven only by their files

### Requirement: SW7 The review of the steps is made by another agent
`repasa-spec` SHALL be done only when an agent that wrote no file of the change but `GAPS.md` reviewed it, with a brief of
the program, on the specification that is there. That SHALL be read in its transcript, `GAPS.md` as it wrote it included. A
later version SHALL need a review of each requirement that is new, or that changed without one of its findings naming it.
What `GAPS.md` says of itself SHALL prove nothing.

#### Scenario: The author reviews itself
- **GIVEN** a `GAPS.md` that says that another agent made it, and no such agent
- **WHEN** the steps are looked at
- **THEN** `repasa-spec` is not done, and the reason says so

#### Scenario: The specification grew afterwards
- **GIVEN** a reviewed specification with a new requirement that no finding asked for
- **WHEN** the steps are looked at
- **THEN** a review of that requirement is asked for, not of all of them

#### Scenario: The author adds the finding
- **GIVEN** a `GAPS.md` where the author wrote a finding afterwards that asks for the new requirement
- **WHEN** the steps are looked at
- **THEN** it does not count: the findings are those of the reviewer's transcript

#### Scenario: The reviewer hydrates too
- **GIVEN** a reviewer that also changed the specification
- **WHEN** the steps are looked at
- **THEN** its review does not count for what it wrote

#### Scenario: Reviewed again after the code
- **GIVEN** steps that were done when the product was first written, and a later review of the same flow
- **WHEN** the next product file is written
- **THEN** it passes: the verdict is compared with the reviews from before the code

#### Scenario: A review from before this control
- **GIVEN** a change with a commit or a transcript that dates its work before the control acted here
- **WHEN** its work goes on
- **THEN** it is not held, and it is listed as not proven; without such a date it is held like any other

### Requirement: SW8 The framework ran, and its files alone prove nothing
A step SHALL be done only when a transcript shows it loaded for that change, the whole text of its `SKILL.md` read by the
same agent, and its files written afterwards by it or by an agent it launched. The review SHALL come after the load of
`repasa-spec`, and the ready verdict and a passing validation after the review. This SHALL hold for a session, a supervisor
and any helper of either.

#### Scenario: Files written by hand
- **GIVEN** a change with complete `VERIFY.md`, `GAPS.md` and `READY-TO-APPLY.md`, and no load of either step in any transcript
- **WHEN** a product file is written, or the branch is integrated
- **THEN** it is refused, and the text says that the files are there and that the framework was never run

#### Scenario: A helper launched by a supervisor
- **GIVEN** the same files, written by a subagent of the supervisor
- **WHEN** that subagent, or another one, writes a product file
- **THEN** it is refused in the same way

#### Scenario: Loaded for another change
- **GIVEN** an agent that loaded both steps for one change and wrote the files of two
- **WHEN** the steps of the second are looked at
- **THEN** they are missing

#### Scenario: Loaded and not used
- **GIVEN** files written before the load and not touched after it
- **WHEN** the steps are looked at
- **THEN** the step is missing: its files have to be written again, or completed, with the framework loaded

#### Scenario: The tool refuses the skill
- **GIVEN** an agent whose `Skill` call failed and that read the whole text of the step
- **WHEN** it wrote the files afterwards and another agent reviewed them
- **THEN** the step is done, with the order looked for in the first message of that agent; a text read in part, a search in it, or a failed call alone do not count

#### Scenario: Only the pointer was loaded
- **GIVEN** a command of five lines that says which file to follow, loaded, and that file never read
- **WHEN** the steps are looked at
- **THEN** the step is missing, and the text names the file

#### Scenario: One loads and another writes
- **GIVEN** a session that loaded and read the step and gave the writing to an agent it launched afterwards
- **WHEN** the steps are looked at
- **THEN** the step is done; with an agent launched before the load it is not

#### Scenario: Written by a program
- **GIVEN** files of the change written from the shell, by a script or by the `openspec` command
- **WHEN** the steps are looked at
- **THEN** their author is the agent whose call wrote them; when none is found the step is missing and the reason says that

#### Scenario: The search does not end
- **GIVEN** transcripts that take longer than the time of the call, or that cannot be read
- **WHEN** a product file is written, and later the branch is integrated
- **THEN** the edit passes and is noted as not looked at; the integration looks with its own time, and refuses with the command that looks again

#### Scenario: One prepares and another writes the code
- **GIVEN** an agent that did both steps and a second one that only writes the code
- **WHEN** the second writes a product file in that checkout
- **THEN** it passes

#### Scenario: The transcripts were cleaned
- **GIVEN** steps found done, whose transcripts no longer exist
- **WHEN** they are looked at again
- **THEN** they are still done; with a change of the specification that no finding asked for, or with the kept fact edited, they are not

### Requirement: SW9 The request carries his literal words
The request with which `prepara-tarea` was loaded SHALL contain, to the letter and whole, the piece of the order that was
voted, or his message when he said the role. A summary, a part, a number of an order or a path to a file SHALL NOT count. The words SHALL never be copied into the repository.

#### Scenario: A summary instead of the order
- **GIVEN** a load whose request tells the order in other words
- **WHEN** the steps are looked at
- **THEN** `prepara-tarea` is missing, and the text shows from which word on it is not there

#### Scenario: Only a pointer
- **GIVEN** a load whose request says where the order is written
- **WHEN** the steps are looked at
- **THEN** it is missing

#### Scenario: The order arrived with the brief
- **GIVEN** a helper that got the literal order in its first message and loaded the step with only the name of the change
- **WHEN** the steps are looked at
- **THEN** it is missing: the framework has to receive the order

#### Scenario: Work without an order of his
- **GIVEN** a piece voted as the task of an agent
- **WHEN** the steps are looked at
- **THEN** the words compared are those of the voted task

### Requirement: SW10 A refusal can be solved
Each refusal of this control SHALL say in one sentence what stops the work and in another the next step that solves it, with
the command and the change filled in. It SHALL never leave as the only way out to repeat the call, nor a step that this
machine or this project does not have.

#### Scenario: He ordered it and a control stops it
- **GIVEN** an order of the developer that this control holds
- **WHEN** the session reads the refusal
- **THEN** it can tell him in one sentence what is missing, and go on by itself without asking him

#### Scenario: The skill of the step is not installed
- **GIVEN** a project where the skill of a step is not in it nor in the machine
- **WHEN** a feature is held for that step
- **THEN** the text says that it is missing and the command that installs it

#### Scenario: The steps were done on another machine
- **GIVEN** a change that arrived with its files and whose transcripts are not here
- **WHEN** it is held
- **THEN** the text says so, and that loading the two steps again with the order, and one new review, is enough

### Requirement: SW11 It starts where it is being proven
These controls SHALL act only where `order-ledger` (OL11) says that they do. Work in hand SHALL be exempt only by a fact with
a date from before they acted there. Where they do not act, the steps SHALL be judged as today.

#### Scenario: A change in hand on the first day
- **GIVEN** a change whose steps are files, with its first commit from before
- **WHEN** its session goes on, and its branch is integrated
- **THEN** both pass, and the listing says that its steps are not proven

#### Scenario: Another project
- **GIVEN** a project where they do not act yet
- **WHEN** its supervisor integrates
- **THEN** nothing new is asked

### Requirement: SW12 The specification answers the order
Before the ready verdict each clause SHALL have a requirement, and each requirement SHALL say if it is literal, with words
that are in the order, a paraphrase, or added by the agent. An agent that saw only the order SHALL list its defensible
readings. Another, that saw only the specification, SHALL tell what it delivers, and the first SHALL compare that with the
order. The plan MAY add and SHALL NOT remove: each thing left out SHALL name what allows it.

#### Scenario: A clause without a requirement
- **GIVEN** an order of four clauses and a specification that answers three
- **WHEN** the verdict is looked at
- **THEN** `repasa-spec` is not done, and the text names the clause

#### Scenario: A list of the agent's own solutions
- **GIVEN** a valid specification whose requirements are all added by the agent
- **WHEN** the verdict is looked at
- **THEN** it is refused before any code, with every clause unanswered

#### Scenario: Literal, and it is not
- **GIVEN** a requirement marked literal with words that are not in the order, or that belong to another clause
- **WHEN** the table is recorded
- **THEN** it is refused and shows them

#### Scenario: Added by the agent
- **WHEN** a specification has requirements that no clause asks for
- **THEN** they are counted, each with its reason, and go with the result to the developer

#### Scenario: Two readings
- **GIVEN** an order that two readings answer with visibly different results
- **WHEN** nothing in it chooses
- **THEN** what is documented, or the decision panel, chooses; the reading, its source and what the other would have given are written and told in one line, and the work does not stop

#### Scenario: Readings and no choice
- **GIVEN** two readings listed and a specification that follows one without saying so
- **WHEN** the verdict is looked at
- **THEN** it is refused

#### Scenario: Complete, valid, and about something else
- **GIVEN** a specification with a requirement for each clause that delivers another thing
- **WHEN** what it delivers is told by who saw only the specification, and compared with the order
- **THEN** each thing missing, extra or misunderstood is a finding of the review, and it is not ready while one is open

#### Scenario: The author does not agree with the comparison
- **GIVEN** a finding of the comparison that the author holds to be wrong
- **WHEN** it stays after the specification was told and compared again
- **THEN** the decision panel decides with the words of the order, and its reason is kept; the author cannot close it

#### Scenario: A reader that saw too much
- **GIVEN** a reader of the specification that got the order, or a reader of the order that opened the change
- **WHEN** the steps are looked at
- **THEN** its reading does not count, and the text says what it opened

#### Scenario: Left out because it is difficult
- **GIVEN** a non-goal, or something put off, that a clause asks for
- **WHEN** what allows it is a reason of the agent
- **THEN** it is refused; with his words it is allowed, and with another piece that will do it the clause stays open in the ledger

#### Scenario: He adds something when the specification is ready
- **GIVEN** a new message of his for the same piece
- **WHEN** it is cut
- **THEN** only its clauses, and the requirements that change, are looked at again

#### Scenario: His words in the repository
- **GIVEN** a file of the change with a stretch of the order
- **WHEN** the steps are looked at
- **THEN** it is refused, with the file and the line
