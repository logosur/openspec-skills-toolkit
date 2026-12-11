# Spec Delta — watch-duty-coverage

## Purpose

Makes a watch duty that exists only as text in the supervision skill visible as such, so a duty cannot look specified
while nothing enforces it. Detector: `supervisor-lock skill-lint`, which `./install.sh doctor` already runs on the
installed skill. Gate: a piece test that runs it on the skill in the repository, so the toolkit's `full` suite fails.

## ADDED Requirements

### Requirement: Every signal of the reference is emitted by code, and every emitted signal is documented
`supervisor-lock skill-lint` SHALL compare the signal names in the first column of the signal table of
`reference/vigilancia.md` with the list `watch.SIGNALS` of the supervision code, and SHALL report as a problem each name
present in only one of them. `watch.SIGNALS` SHALL contain every first word the watcher can print.

#### Scenario: A documented signal nobody emits
- **GIVEN** a copy of the reference whose table has a row `FOO` and code whose `SIGNALS` lacks it
- **WHEN** `skill-lint` runs on that copy
- **THEN** it reports `FOO` as documented but not emitted and exits non-zero

#### Scenario: An emitted signal nobody documents
- **GIVEN** `SIGNALS` contains `DEADWAIT` and the table has no such row
- **WHEN** `skill-lint` runs
- **THEN** it reports `DEADWAIT` as emitted but not documented and exits non-zero

#### Scenario: The shipped skill
- **WHEN** `skill-lint` runs on the skill as shipped by this change
- **THEN** it reports no signal problem

### Requirement: Every deadline of the reference names its detector
The table «Plazos por defecto» of `reference/vigilancia.md` SHALL have a `Detector` column. `skill-lint` SHALL report as a
problem a row whose cell is empty, SHALL accept a signal or command name, or the literal `ninguno (solo texto)`, and
SHALL print how many rows are text only.

#### Scenario: Empty detector cell
- **GIVEN** a row of «Plazos» with an empty `Detector` cell
- **WHEN** `skill-lint` runs
- **THEN** it reports that row and exits non-zero

#### Scenario: Text-only rows are counted
- **GIVEN** three rows marked `ninguno (solo texto)` and the others naming a signal
- **WHEN** `skill-lint` runs
- **THEN** it exits 0 and prints that 3 deadlines have no detector

#### Scenario: Background commands are covered
- **WHEN** `skill-lint` runs on the skill as shipped by this change
- **THEN** the row «Comando en segundo plano» names `DEADWAIT`
