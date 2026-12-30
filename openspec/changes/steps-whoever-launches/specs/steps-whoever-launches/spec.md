# steps-whoever-launches

## ADDED Requirements

### Requirement: SW1 The steps are owed by the work, not by who does it
A change to a product file by the owner of a supervision, by one of its helper sessions, or by a subagent of any of them
SHALL be judged as the same change by a session it opened: the same vote, the same signals, the same steps for a feature and
none for a small fix, the same free paths.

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
SHALL NOT free another. A support declared there SHALL end with a new order of the developer, with another branch in that
checkout, or after twelve hours.

#### Scenario: Two helpers at once
- **GIVEN** two worktrees, one with its steps and one without
- **WHEN** a subagent of the supervisor writes in each
- **THEN** the first passes, the second is denied, and the first still passes afterwards

#### Scenario: A small fix
- **GIVEN** a worktree without a signal of a feature, and an order voted as a small fix for it
- **WHEN** the subagents of the supervisor work
- **THEN** they can change the product there without steps, and in no other checkout

#### Scenario: An old support
- **GIVEN** a support declared by the supervisor for the main checkout
- **WHEN** the developer orders something else, the checkout changes branch, or twelve hours pass
- **THEN** the next change to the product there is held until the role is declared again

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

#### Scenario: He says it on a call
- **GIVEN** the developer, on a voice call, says that the work is a small fix
- **WHEN** the supervisor quotes him
- **THEN** it counts like a typed word

### Requirement: SW4 Coordinating needs no steps
Reading, testing, launching agents, writing under `openspec/changes/` and every `supervisor-lock` command SHALL be asked
nothing of the supervisor.

#### Scenario: A supervisor that only coordinates
- **WHEN** it reads, lists sessions, launches a subagent or writes a proposal
- **THEN** no call is held and no role is asked for

### Requirement: SW5 A change without its steps is not integrated
`supervisor-lock integrate` SHALL refuse, before it starts the command, a merge or a push that brings product files when a
step that would hold their edit is not done in the commit that arrives, and SHALL name the change and what is missing. That
includes a branch with neither a change nor a vote for a small fix, and a change archived on the way. A git that cannot answer SHALL refuse with its reason.

#### Scenario: A branch with a bare change
- **GIVEN** a branch with product files and a change that only has its proposal
- **WHEN** the supervisor merges it through `integrate`
- **THEN** nothing is merged and the text names the change and the missing steps

#### Scenario: The files were written in the worktree and not committed
- **GIVEN** a change whose review exists on disk but not in the commit
- **WHEN** the branch is integrated
- **THEN** it is refused: only what arrives counts

#### Scenario: A feature branch without a change
- **GIVEN** a branch with product files, no OpenSpec change and no vote for a small fix
- **WHEN** it is integrated
- **THEN** it is refused: this is how the work of a run without a conversation is found

#### Scenario: Archived on the way
- **GIVEN** a branch that adds a bare change and archives it
- **WHEN** it is integrated with its product files
- **THEN** it is refused

#### Scenario: Only a proposal
- **GIVEN** a branch that only brings files under `openspec/changes/`
- **WHEN** it is integrated
- **THEN** its missing steps do not stop it

### Requirement: SW6 Nothing is loosened for the sessions of a supervisor
This change SHALL free no session that a supervisor opened, and none of its subagents, of a step it owes today. Who says
that a piece is a small fix is changed by `feature-or-fix-by-vote`, not here.

#### Scenario: The tests that exist
- **WHEN** the tests of `supervised-session-roles` run
- **THEN** what was held is still held; the ones that change are the one that asserted the exemption, and those where a
  session or a supervisor gave support alone, that now need a vote

### Requirement: SW7 The review of the steps is made by another agent
`repasa-spec` SHALL be done only when an agent that wrote no file of the change reviewed it, with a brief of the program, on
the specification that is there. That SHALL be read in its transcript. A review of an older text SHALL count while only the
answer to its own findings changed. The words of `GAPS.md` SHALL prove nothing.

#### Scenario: The author reviews itself
- **GIVEN** a `GAPS.md` that says that another agent made it, and no such agent
- **WHEN** the steps are looked at
- **THEN** `repasa-spec` is not done, and the reason says so

#### Scenario: The specification grew afterwards
- **GIVEN** a reviewed specification with a new requirement that no finding asked for
- **WHEN** the steps are looked at
- **THEN** the review is asked for again

#### Scenario: A review from before this control
- **GIVEN** a change with a commit or a transcript that dates its work before the installation
- **WHEN** its work goes on
- **THEN** it is not held, and it is listed as not proven; without such a date it is held like any other

### Requirement: SW8 The framework ran, and its files alone prove nothing
`prepara-tarea` and `repasa-spec` SHALL each be done only when the transcript of an agent that wrote the change shows that
step loaded for that change, or its text read whole, and the files of the step written after it. The review SHALL come after
the load of `repasa-spec`, and the ready verdict and a passing validation after the review. This SHALL hold for a session,
a supervisor and any helper of either.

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
- **THEN** the step is done; a text read in part, a search in it, or a failed call alone do not count

#### Scenario: One prepares and another writes the code
- **GIVEN** an agent that did both steps and a second one that only writes the code
- **WHEN** the second writes a product file in that checkout
- **THEN** it passes

#### Scenario: The transcripts were cleaned
- **GIVEN** steps found done, whose transcripts no longer exist
- **WHEN** they are looked at again
- **THEN** they are still done; with a change of the specification that no finding asked for, or with the kept fact edited, they are not

### Requirement: SW9 The request carries his literal words
The request with which `prepara-tarea` was loaded SHALL contain, to the letter, each clause of the order that the piece
answers to: the text that was voted, or his message when he said the role. A summary, a number of an order or a path to a
file SHALL NOT count. The words SHALL never be copied into the repository.

#### Scenario: A summary instead of the order
- **GIVEN** a load whose request tells the order in other words
- **WHEN** the steps are looked at
- **THEN** `prepara-tarea` is missing, and the text names the clause that is not there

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
the command and the change filled in. It SHALL never leave as the only way out to repeat the call.

#### Scenario: He ordered it and a control stops it
- **GIVEN** an order of the developer that this control holds
- **WHEN** the session reads the refusal
- **THEN** it can tell him in one sentence what is missing, and go on by itself without asking him
