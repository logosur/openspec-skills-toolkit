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
- **GIVEN** a change whose steps were complete at the installation
- **WHEN** its work goes on
- **THEN** it is not held
