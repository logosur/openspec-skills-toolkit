# supervision-code-structure Specification

## ADDED Requirements

### Requirement: The structure of the supervision code is measured against a saved baseline
The catalog validator SHALL measure the supervision package and the Python hooks, known by their first line, and SHALL
fail on any entry that is new or worse than the versioned baseline. It SHALL measure: imports that are part of a cycle,
functions over 60 lines or 15 branches, handlers that swallow everything, and questions answered outside their one home.

#### Scenario: The tree as it is saved
- **GIVEN** a tree that measures the same as its baseline
- **WHEN** the validator runs
- **THEN** it reports nothing about the structure

#### Scenario: A cycle hidden in a function
- **GIVEN** a module that starts importing, inside a function, another one that already reaches it
- **WHEN** the validator runs
- **THEN** it fails and names that import

#### Scenario: A long function in a module or in a hook without extension
- **GIVEN** a new function of more than 60 lines in either place
- **WHEN** the validator runs
- **THEN** it fails and names the function

#### Scenario: A known exception that grows
- **GIVEN** a function already in the baseline
- **WHEN** it gains one line
- **THEN** the validator fails and gives both figures

#### Scenario: One more silent handler, one more second home
- **GIVEN** a file that adds a handler that swallows everything, or its own answer to a question that has a home
- **WHEN** the validator runs
- **THEN** it fails and names the file

### Requirement: Every module states one job
Each module of the package SHALL begin its documentation with `Job:` and one sentence that joins nothing: no "and" and
no semicolon. A module that lacks it, or joins two jobs, SHALL be an entry of the baseline; a new one SHALL fail.

#### Scenario: A new module without its job
- **GIVEN** a new module whose documentation does not begin with `Job:`
- **WHEN** the validator runs
- **THEN** it fails and names the module

#### Scenario: Two jobs in one sentence
- **GIVEN** a module that declares `Job: reads the queue and tells the supervisor.`
- **WHEN** the validator runs
- **THEN** it fails and names the module

### Requirement: An exception that no longer applies fails
The validator SHALL fail when an entry of the baseline has improved or gone and the baseline still holds the old figure, so
that the improvement cannot be lost later without anyone noticing.

#### Scenario: An improvement that nobody recorded
- **GIVEN** a baseline entry whose function was shortened
- **WHEN** the validator runs
- **THEN** it fails and says how to record it

### Requirement: Recording never accepts a worse structure by itself
The recording command SHALL lower or remove entries on its own and SHALL refuse new or worse ones unless a reason is given;
the reason SHALL stay in the baseline next to the entries it covers, and SHALL be removed with the last of them.

#### Scenario: Recording after something got worse
- **GIVEN** a tree with a new long function
- **WHEN** the baseline is recorded without a reason
- **THEN** the command fails, names it and changes nothing

#### Scenario: Two branches meet
- **GIVEN** an integration that brings an accepted new entry
- **WHEN** it is recorded with its reason
- **THEN** the validator passes and the baseline shows the reason and the entry
