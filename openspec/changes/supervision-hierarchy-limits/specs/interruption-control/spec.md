## ADDED Requirements

### Requirement: I9 No text pushes towards asking
A lint SHALL fail when an installed skill, command, rule or hook text tells a session to ask the developer without
pointing to the test of I2. A passage may be excepted only by name and with its reason.

#### Scenario: A command that asks which one
- **GIVEN** a command that, without an argument, tells the session to ask which change to summarize
- **WHEN** the lint runs
- **THEN** it fails with the file and line, until the command chooses by a rule and says which one it took

### Requirement: I10 Interruptions are measured
Every dialog SHALL be logged with its session, its reason and its items, allowed or not. The round of the root SHALL show
those of its project since the last one, with the answers equal to the option or default the session had proposed.
An item of a project that was asked with no right to it SHALL be a finding of that round.

#### Scenario: He only confirmed
- **GIVEN** three dialogs of the project, in two of which he chose what had been proposed
- **WHEN** the root does its round
- **THEN** it sees three interruptions, their reasons, and that two were answered as proposed

### Requirement: I14 Both errors of the control are measured and bounded
Over the collected questions and over those of each later month, judged by somebody who did not write the control, it SHALL
NOT stop more than 2 % of the needed questions once their reason is complete, nor let through more than 25 % of the needless
ones. A later change SHALL run `cases/interruptions.json` and SHALL fail when a case loses its verdict.

#### Scenario: A change that makes it stricter
- **GIVEN** a change of the control that denies any question with a recommended option
- **WHEN** the cases run
- **THEN** the run fails and names the needed questions it stopped

#### Scenario: A month of real use
- **GIVEN** the log of a month with 200 questions, allowed and denied
- **WHEN** a reader who did not write the control judges them
- **THEN** both shares are written down, and a share over its bound opens a mission to correct the control
