# developer-brevity Specification

## Purpose

TBD - created by archiving change reuse-panel-brevity. Update Purpose after archive.

## Requirements

### Requirement: The developer is told only what matters, unless they ask

The core module SHALL install the always-loaded rule `contar-lo-justo.md`. By default a message SHALL say in two or three
sentences what finished, what comes next and what changes for the developer, without library names, files, branches or
internal figures. A failure that affects them, or something unchecked, MUST always be said, in one sentence.

#### Scenario: A long technical result

- **GIVEN** a finished piece of work with a long technical log
- **WHEN** the developer is told
- **THEN** the message has two or three sentences and names no library, file, branch or internal figure

#### Scenario: A failure that affects the developer

- **GIVEN** the same log contains a failure that affects their users
- **WHEN** the developer is told
- **THEN** the message says it in one sentence

#### Scenario: Asking for the rest and for one thing

- **GIVEN** the short message was sent
- **WHEN** the developer asks for the rest, and later about one of the matters
- **THEN** the first answer has one line per matter and the second gives the detail of that matter only

#### Scenario: The default installation stays inside its budget

- **WHEN** `test_default_installation_budget` measures the always-loaded text
- **THEN** it is at most 9000 characters
