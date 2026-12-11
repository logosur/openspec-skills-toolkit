## ADDED Requirements

### Requirement: The catalog carries nothing of one project

The validator SHALL fail (rule `catalog-agnostic`) when a file of the catalog (`.claude/{commands,skills,scripts}`,
`.cursor/{commands,skills,rules,scripts}`, `docs/openspec/`) carries a shape that belongs to one project, or cites a
rule, a skill or a script that the catalog does not ship (`unshipped-reference`). A path with a `<placeholder>` is not
a citation. The rule SHALL be covered by the validator's tests, one of which runs it on the real catalog.

#### Scenario: A hard-coded test command

- **GIVEN** a skill that tells the reader to run a workspace-scoped package script as the E2E command
- **WHEN** the validator runs
- **THEN** it reports `catalog-agnostic` for that file and line and exits non-zero

#### Scenario: A citation of a rule the catalog does not ship

- **GIVEN** a skill that cites a `.mdc` rule that exists in no tree of the catalog
- **WHEN** the validator runs
- **THEN** it reports `catalog-agnostic` with `unshipped-reference` for that file and line

#### Scenario: The files where a project documents its commands

- **GIVEN** the stack-agnostic skill listing `Makefile`, `package.json` and compose files as places to read
- **WHEN** the validator runs
- **THEN** it reports nothing for that text

### Requirement: The agnostic patterns and their exceptions are data

The shapes the rule looks for SHALL live in `scripts/agnostic-patterns.yaml`, each with an id, a regular expression
and its reason, so a new shape is added without editing code. Every accepted exception SHALL be declared in the same
file with its pattern, path and reason, and an exception that matches nothing SHALL fail.

#### Scenario: A pattern without a reason

- **GIVEN** a pattern entry with an id and a regular expression and no reason
- **WHEN** the validator runs
- **THEN** it reports the entry and exits non-zero

#### Scenario: An exception that matches nothing

- **GIVEN** an exception in `scripts/agnostic-patterns.yaml` whose path no longer has the finding
- **WHEN** the validator runs
- **THEN** it reports the dead exception and exits non-zero

### Requirement: The catalog reads the project's own override first

Wherever a command or skill needs a value of the consuming project (stack, commands, base URL, paths, evidence
folders, high-risk domains, rules), it SHALL read `.claude/toolkit-override/openspec.md` of that project
(`.cursor/toolkit-override/openspec.md` in the Cursor tree) before the project's documentation, and SHALL stop or ask
once when neither answers. The export SHALL never write, overwrite or delete that file. A template SHALL ship in
`docs/openspec/templates/`.

#### Scenario: No override and no documentation

- **GIVEN** a consuming project with neither the override file nor a documented test command
- **WHEN** a skill needs the command
- **THEN** it reports the missing value instead of using a toolkit example

### Requirement: The catalog leaves no code span open

The validator SHALL fail (rule `inline-code`) when a line of a Markdown file of the catalog (`.md`, `.mdc`), outside a
fenced block, has an odd number of backticks, because that is what a reference cut off in the middle looks like. The
rule SHALL be covered by the validator's tests, one of which runs it on the real catalog.

#### Scenario: A reference cut off after its opening backtick

- **GIVEN** a skill line that names a section of the override and stops right after the opening backtick
- **WHEN** the validator runs
- **THEN** it reports `inline-code` for that file and line and exits non-zero

#### Scenario: A backtick inside a fenced block

- **GIVEN** a fenced shell block with a single backtick in one of its lines
- **WHEN** the validator runs
- **THEN** it reports nothing for that block
