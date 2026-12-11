# catalog-validation Specification

## Purpose

One validator command that checks the whole catalog: parity between the Cursor and Claude Code trees, valid frontmatter
and skill folders, documentation coverage, and the consistency of the global tree. It exists so a broken or drifting
catalog is caught in a single run, locally and in the full cloud test suite, with every finding reported at once.

## Requirements

### Requirement: Global tree consistency
The validator SHALL also check the global tree: every source listed in a module manifest exists; every file under `global/` belongs to exactly one module; every hook fragment command points to a destination some enabled module installs; every hook has a contract; every rule, script or skill cited by a global piece exists in the toolkit or is declared optional in its module.

#### Scenario: Orphan file
- **WHEN** a file under `global/` is not listed by any module
- **THEN** the validator reports an `ERROR` naming the file

#### Scenario: Dangling hook
- **WHEN** a hook fragment calls a script that no module installs
- **THEN** the validator reports an `ERROR` naming the fragment and the command

### Requirement: Parity scope
Parity between `.cursor/` and `.claude/` SHALL keep applying to the per-project catalog only; skills under `global/skills/` are outside parity.

#### Scenario: Global-only skill
- **WHEN** `global/skills/foo/` exists and no `.cursor/skills/foo/`
- **THEN** no parity error is reported

### Requirement: Single validation entry point
The toolkit SHALL provide one command, runnable from the repository root with no arguments, that validates the whole catalog and exits `0` when there are no errors and `1` when there is at least one error. Warnings SHALL NOT change the exit code.

#### Scenario: Clean catalog
- **WHEN** the validator runs on a catalog that breaks no rule
- **THEN** it exits `0` and prints a summary line with the number of errors (`0`) and warnings

#### Scenario: One broken rule
- **WHEN** the validator runs on a catalog where exactly one rule is broken
- **THEN** it exits `1` and the report names the offending file path and the rule

#### Scenario: Warnings only
- **WHEN** the only findings are warnings
- **THEN** the validator exits `0` and still lists every warning with its file path

### Requirement: Report every finding in one run
The validator SHALL evaluate every rule on every file and report all findings in a single run, each as one line with severity (`ERROR` or `WARN`), file path and a message naming the rule. It SHALL NOT stop at the first error.

#### Scenario: Several errors at once
- **WHEN** two different files each break a different rule
- **THEN** one run reports both findings and exits `1`

### Requirement: Command set parity
Every command file present in `.cursor/commands/` SHALL have a file with the same name in `.claude/commands/`, and vice versa, unless the asymmetry is declared in the exceptions file.

#### Scenario: Command only in one tree
- **WHEN** `.claude/commands/foo.md` exists and `.cursor/commands/foo.md` does not, with no exception declared
- **THEN** the validator reports an `ERROR` naming `foo.md` and the tree it is missing from

### Requirement: Skill set parity
Every skill folder in `.cursor/skills/` SHALL have a folder with the same name in `.claude/skills/`, and vice versa, unless declared in the exceptions file. The four skills that Cursor ships only as rules (`00-openspec-stack-agnostic`, `openspec-e2e-regression-guard`, `openspec-extract-spec-from-doc`, `openspec-fix-changes-gitignore`) SHALL be declared there, each with a reason.

#### Scenario: Declared Claude-only skill
- **WHEN** `.claude/skills/00-openspec-stack-agnostic/` exists, has no Cursor skill folder, and is declared as Claude-only
- **THEN** the validator reports no finding for it

#### Scenario: Undeclared skill asymmetry
- **WHEN** a skill folder exists in only one tree and is not declared
- **THEN** the validator reports an `ERROR` naming the skill and the missing tree

### Requirement: Description parity across trees
A command or skill present in both trees SHALL carry the same `description` in both, unless the divergence is declared in the exceptions file with a reason.

#### Scenario: Declared divergence
- **WHEN** `exporta-spec` describes rule bundles only in the Cursor tree and the divergence is declared
- **THEN** the validator reports no finding for it

#### Scenario: Undeclared divergence
- **WHEN** a skill's `description` differs between trees with no declared exception
- **THEN** the validator reports an `ERROR` showing both descriptions

### Requirement: Frontmatter validity
Every command file, skill `SKILL.md` and Cursor rule `.mdc` SHALL open with a frontmatter block that parses as YAML into a mapping. A file without frontmatter, or whose frontmatter does not parse, SHALL be an `ERROR`.

#### Scenario: Unparseable frontmatter
- **WHEN** a skill description contains an unquoted `: ` that makes the YAML invalid
- **THEN** the validator reports an `ERROR` with the file path and the parser message

### Requirement: Allowed and required frontmatter keys
Each file kind SHALL have only the keys its tree uses today and SHALL have the required ones:
- skills (both trees): required `name`, `description`; allowed `disable-model-invocation`, `license`, `compatibility`, `metadata`;
- `.claude/commands`: required `description`; allowed `argument-hint`;
- `.cursor/commands`: required `description`; allowed `name`, `id`, `category`, `argument-hint`;
- `.cursor/rules`: required `description`, `alwaysApply`; allowed `globs`.

#### Scenario: Unknown key
- **WHEN** a skill frontmatter contains `model: opus`
- **THEN** the validator reports an `ERROR` naming the key and the allowed set

#### Scenario: Missing required key
- **WHEN** a Cursor rule has no `alwaysApply`
- **THEN** the validator reports an `ERROR`

### Requirement: Skill name matches its folder
A skill's `name` SHALL equal its folder name, and every skill and command name SHALL be kebab-case (lowercase letters, digits and single hyphens).

#### Scenario: Name drift
- **WHEN** `.claude/skills/qa/SKILL.md` declares `name: qa-report`
- **THEN** the validator reports an `ERROR`

### Requirement: Skill folders are real skills
Every folder directly under `.claude/skills/` or `.cursor/skills/` SHALL contain a `SKILL.md`, except folders declared as skill groups in the exceptions file; the skills inside a declared group SHALL be validated like top-level skills.

#### Scenario: Declared group
- **WHEN** `openspec/` holds no `SKILL.md`, is declared as a group, and contains `openspec-explore/SKILL.md`
- **THEN** no finding is reported for `openspec/` and `openspec-explore` is validated

#### Scenario: Stray folder
- **WHEN** a folder under `skills/` has no `SKILL.md` and is not a declared group
- **THEN** the validator reports an `ERROR`

### Requirement: README coverage
Each tree's `skills/README.md` SHALL mention every skill folder of that tree by its folder name, including skills inside declared groups.

#### Scenario: Skill missing from README
- **WHEN** `.claude/skills/qa/` exists and `.claude/skills/README.md` never mentions `qa`
- **THEN** the validator reports an `ERROR` naming the skill and the README

### Requirement: No dead exceptions
Every entry in the exceptions file SHALL carry a non-empty `reason` and SHALL match at least one existing file or asymmetry. An entry that matches nothing SHALL be an `ERROR`.

#### Scenario: Exception outlives its cause
- **WHEN** the exceptions file declares `foo` as Claude-only but no `foo` skill exists in either tree
- **THEN** the validator reports an `ERROR` asking to remove the entry

#### Scenario: Exception without reason
- **WHEN** an exception entry has no `reason`
- **THEN** the validator reports an `ERROR`

### Requirement: Non-blocking hygiene warnings
The validator SHALL report as `WARN`, without failing: a second frontmatter-like block (`---` … `---` holding `name:` or `description:`) at the start of a skill body; and a Cursor rule whose `description` differs from its homonym skill's.

#### Scenario: Stale inner frontmatter
- **WHEN** `aplica-tarea/SKILL.md` repeats a `---` block with `name: /aplica-tarea` right after its frontmatter
- **THEN** the validator reports a `WARN` for that file and the exit code is unaffected

### Requirement: The validator is tested
The validator SHALL ship with automated tests that build throwaway catalogs and assert, for each rule, one passing case and one failing case, plus the exit code contract.

#### Scenario: Rule without a test
- **WHEN** a contributor adds a rule to the validator without a failing-case test
- **THEN** the review checklist in the validator's documentation flags it as incomplete

### Requirement: CI runs the validator
The repository SHALL run the validator and its tests on every push and pull request, and the run SHALL fail when either fails.

#### Scenario: Pull request breaks parity
- **WHEN** a pull request adds a command to `.claude/commands/` only
- **THEN** the CI check fails and its log shows the validator's `ERROR` line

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
