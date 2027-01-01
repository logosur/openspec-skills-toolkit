# base-project-panel Specification

## Purpose

TBD - created by archiving change reuse-panel-brevity. Update Purpose after archive.

## Requirements

### Requirement: A panel chooses the projects to build on

When work is to be based on someone else's code and the project is not named, `panel-de-decision` SHALL be convened without
being asked, with three members, or five when there are more than three candidates, never an even number. Each member MUST
read the candidates' code at the exact commit. Enough useful material decides; stars and reputation only guide. The result
SHALL be one to three projects with their role and what each brings to each capability.

#### Scenario: "Base it on something from GitHub"

- **GIVEN** a request to base a feature on something from GitHub, with no project named
- **WHEN** the change is prepared
- **THEN** the panel is convened without asking the developer

#### Scenario: Famous project with little to use

- **GIVEN** a candidate with many stars and almost no useful code, and a small one that covers more capabilities
- **WHEN** a member votes after reading both
- **THEN** the small one is voted in and the famous one out

#### Scenario: An ordinary library

- **GIVEN** a common piece solved by installing a library
- **WHEN** it is decided
- **THEN** no panel is convened

#### Scenario: Unanimity with five members

- **GIVEN** a panel of five
- **WHEN** it votes whether the decision is a radical direction
- **THEN** only five of five is unanimity
