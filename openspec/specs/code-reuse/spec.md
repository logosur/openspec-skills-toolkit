# code-reuse Specification

## Purpose

TBD - created by archiving change reuse-panel-brevity. Update Purpose after archive.

## Requirements

### Requirement: Preparing a change classifies its pieces and searches for the common ones

Every stage that prepares a change SHALL, before the design and without being asked, split the spec into domain and common
pieces as `docs/openspec/reuse.md` says, split the mixed ones, search each common piece in the order repository, platform,
library, projects, and record what was found and decided. The classification MUST NOT be asked to the developer.

#### Scenario: A spec that names no outside source

- **GIVEN** a spec that never mentions an outside project, with a business rule and a generic need
- **WHEN** the change is prepared
- **THEN** the two are separate rows of `## Reuse`
- **AND** only the generic need has a search

#### Scenario: A rule only this product has

- **GIVEN** a spec whose only piece is a rule of the product
- **WHEN** the change is prepared
- **THEN** it is domain, nothing is searched and the proposal has one line, `Reuse: none, <reason>`

#### Scenario: A mixed piece

- **GIVEN** a requirement that joins who and when with a scheduled sending
- **WHEN** the change is prepared
- **THEN** the rule is a domain piece and the sending is a common piece that is searched

#### Scenario: The repository already solves it

- **GIVEN** a common piece that a class of the repository already does
- **WHEN** it is searched
- **THEN** the search stops there and the decision is to use that class

#### Scenario: A text change

- **GIVEN** a change that only touches a text, a style or a configured value
- **WHEN** it is prepared and reviewed
- **THEN** there is no search, no record and no gap about reuse

#### Scenario: Independent readers

- **GIVEN** two readers who have not seen each other's work and the same spec
- **WHEN** each one classifies its pieces
- **THEN** they agree on which rules are domain and which machinery is common

### Requirement: What comes from another repository is declared

When a change takes or is inspired by something of another repository, its `## Reuse` section SHALL state the URL, the
licence and the full commit hash, and for each outside file what is taken, what is left out and why, and how it is adapted.

#### Scenario: Half of an outside module

- **GIVEN** a change that uses part of one outside module
- **WHEN** it is prepared
- **THEN** its row separates what is taken from what is left out inside that module, with the reason

#### Scenario: Only "inspired by"

- **GIVEN** a spec that only says it is inspired by a project
- **WHEN** its gaps are analysed
- **THEN** the missing declaration is a FACT gap

### Requirement: Implementation waits for the search and the code is checked against the declaration

Implementation MUST NOT start while a common piece has no recorded search. When something is taken from another repository,
someone who did not write the code SHALL compare it with the declaration and with the outside files at the declared commit.

#### Scenario: A common piece with no search

- **GIVEN** a spec with a common piece of more than a few lines and no recorded search
- **WHEN** `openspec-gap-analysis`, `repasa-spec` or `run-spec` reviews it
- **THEN** it is a gap and the implementation does not start

#### Scenario: An undeclared outside rule in the code

- **GIVEN** code that contains a rule of the outside repository that the declaration does not list or lists as left out
- **WHEN** the code is verified
- **THEN** the result is FAIL with the lines on both sides

#### Scenario: The outside repository cannot be read

- **GIVEN** an outside repository that cannot be read at the declared commit
- **WHEN** the code is verified
- **THEN** the result is NOT VERIFIABLE, never PASS
