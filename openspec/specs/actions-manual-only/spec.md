# actions-manual-only Specification

## Purpose

Keep GitHub Actions workflows from starting on their own unless the project declares, with a reason, which ones stay automatic. The declaration is written by the project's supervisor (or by an unsupervised session) and never waits for the developer's approval.

## Requirements

### Requirement: Undeclared automatic workflows are signalled and refused

With the option `actions_manual_only` of the config piece `supervision` on, a workflow of the project whose top-level
`on` has a trigger other than `workflow_dispatch` and `workflow_call` and that the project does not declare SHALL be
listed as `AUTO` by `supervisor-lock workflows` (exit 1), and `actions-trigger-gate` SHALL deny a Write, Edit or
MultiEdit whose resulting workflow has such a trigger.

#### Scenario: An undeclared automatic workflow stays AUTO and cannot be written

- **GIVEN** the option on and `.github/workflows/ci.yml` with `on: pull_request`, not declared
- **WHEN** `supervisor-lock workflows` runs, and a session writes `on: push` to that file
- **THEN** the command prints `AUTO <path> pull_request` and exits 1, and the hook denies the write

### Requirement: The supervisor declares and the developer approves which workflows stay automatic

`actions_auto_allowed` in `<project>/.claude/toolkit-override/supervision.json` SHALL be a key of class `grant-each`
(the developer's decision): the project's supervisor declares each entry with its reason, and
an entry SHALL be in force only once the machine's owner approved it, or when it was already declared before the order
(the baseline of `project-override`). An entry in force with an automatic trigger SHALL be listed as
`ALLOWED <path> <triggers> — <why>` and the hook SHALL let it be written. An entry that waits SHALL be listed as
`PENDING <path> — <why> …`, whether or not its workflow exists; its workflow SHALL stay `AUTO` and the hook SHALL deny
writing it with an automatic trigger.

#### Scenario: A new declaration waits for the developer

- **GIVEN** the option on, a past cutoff, `ios.yml` with `on: push`, and an unapproved `supervision.json` declaring
  `{"workflow": "ios.yml", "why": "the iOS build runs only on macOS"}`
- **WHEN** `supervisor-lock workflows --json` runs and a session writes `on: push` to `ios.yml`
- **THEN** `ios.yml` is in `auto` and in `pending` with that `why`, and the hook denies the write; after
  `project-override approve` it is in `allowed` and the hook allows the write

#### Scenario: A declaration made before the order keeps working

- **GIVEN** the same files, with `supervision.json` modified before the cutoff the library records at its first run
- **WHEN** `supervisor-lock workflows --json` runs
- **THEN** `ios.yml` is in `allowed` and nothing was approved

#### Scenario: The key is listed as granted entry by entry

- **WHEN** `project-override keys --json` runs
- **THEN** `supervision.actions_auto_allowed.class` is `grant-each`

### Requirement: Each pending exception reaches the developer's final batch once

The supervision's detector (`supervisor-lock wait`) SHALL register each declared entry that waits for the developer's
approval once in `ask-queue`, with `--default "No aprobarla"`, a `--blocks` that starts with «nada» (so it never enters
a partial batch) and a stable `--key` per entry; a changed reason is a new entry. An entry already registered SHALL NOT
be registered again, also after its item is answered or closed. A failed registration SHALL be retried at the next scan
and SHALL never stop the detector.

#### Scenario: A pending exception is registered once and is not due

- **GIVEN** the option on, a supervisor, a past cutoff and an unapproved entry for `ios.yml`
- **WHEN** `supervisor-lock wait` runs twice
- **THEN** the project's queue has one open item with default «No aprobarla» naming `ios.yml`, and
  `ask-queue list --due` lists nothing

### Requirement: The reason is mandatory and must be a reason

Each entry SHALL have a `why` of at least 20 characters and 4 distinct words (ignoring case and punctuation) that is not
a placeholder (`<reason>`, `TODO`, `n/a`, `x`, …). An entry that does not SHALL count as absent without voiding the
other entries of the key (the key counts as absent only when no entry is valid); `project-override check` SHALL exit 1
naming the bad entry, and `supervisor-lock workflows` SHALL print a note saying which entries are not in force and why.

#### Scenario: A filler reason does not count and the detector says so

- **GIVEN** the option on, `ios.yml` with `on: push`, and `supervision.json` declaring it with `"why": "needed"`
- **WHEN** `supervisor-lock workflows --json` and `project-override check` run
- **THEN** `ios.yml` is in `auto`, a note names `actions_auto_allowed` and the reason problem, and `check` exits 1

#### Scenario: A repeated word is not four words

- **GIVEN** the same files and `"why": "todo todo todo todo todo"` (or `"x x x x x x x x x x x x"`)
- **WHEN** the same commands run
- **THEN** the result is the one of the previous scenario

#### Scenario: A bad entry voids only itself

- **GIVEN** `ios.yml` and `ci.yml` with automatic triggers and a declaration of both, the first with a real reason and
  the second with `"why": "todo todo todo todo todo"`
- **WHEN** `supervisor-lock workflows --json` and `project-override check` run
- **THEN** `ios.yml` is in `allowed`, `ci.yml` is in `auto`, one note names `ci.yml` and its reason problem and does
  not name `ios.yml`, and `check` exits 1 naming `ci.yml`

### Requirement: Only the supervisor, or an unsupervised session, writes the declaration

`actions-trigger-gate` SHALL deny a Write, Edit or MultiEdit of `.claude/toolkit-override/supervision.json` that changes
the value of `actions_auto_allowed`, unless nobody supervises the project the FILE belongs to (a linked worktree counts
as its repository) or the writing session owns that project's lock. The project is the file's, never the session's
working directory; the reason SHALL say that the project's supervisor decides; an unchanged value SHALL pass.

#### Scenario: A supervised child cannot declare an automatic workflow

- **GIVEN** the option on and a live supervisor lock on the project
- **WHEN** a session that is not the lock owner writes `supervision.json` adding an `actions_auto_allowed` entry
- **THEN** the hook denies and its reason names the supervisor as the one who decides

#### Scenario: The supervisor declares it

- **GIVEN** the same lock
- **WHEN** the lock owner's session writes the same content
- **THEN** the hook allows it

#### Scenario: A child may still edit other keys

- **GIVEN** the same lock and a `supervision.json` with an `actions_auto_allowed` entry
- **WHEN** a supervised child edits only `subprojects`
- **THEN** the hook allows it

### Requirement: The declaration gate reads the file as the project does and fails open

The gate SHALL recognise the file under any spelling of its path and read the current file as the project does
(absent, empty, not JSON or not an object declares nothing; a byte order mark is ignored). A resulting text that is not
a JSON object SHALL be a change of the key only when the current file declares it. When the hook cannot tell, it SHALL
let the call through and record it in its logs.

#### Scenario: A child cannot get round the gate with a file that is not JSON

- **GIVEN** the same lock and a `supervision.json` that holds `{` (or is empty, or holds a JSON array, or starts with a BOM)
- **WHEN** a child writes the JSON that adds `actions_auto_allowed`
- **THEN** the hook denies

#### Scenario: A child cannot erase a declaration with something that is not JSON

- **GIVEN** the same lock and a `supervision.json` that declares `actions_auto_allowed`
- **WHEN** a child writes `{`, an empty file, a JSON array or `{}` over it, or edits it into invalid JSON
- **THEN** the hook denies, and it allows the supervisor to do the same

#### Scenario: The spelling of the path does not matter

- **GIVEN** the same lock
- **WHEN** a child writes the declaration through `toolkit-override//supervision.json`, `toolkit-override/./supervision.json`,
  `x/../toolkit-override/supervision.json`, a symbolic link to the file or to its folder
- **THEN** the hook denies each, and allows the supervisor

#### Scenario: The project of the file decides, not the working directory

- **GIVEN** the same lock and a child whose working directory is outside every supervised project
- **WHEN** it writes the declaration to the supervised project's `supervision.json` (absolute or relative path)
- **THEN** the hook denies; and a supervisor of another project is denied as well, while a session of a project nobody
  supervises passes

#### Scenario: The hook fails open and says so

- **GIVEN** the option on
- **WHEN** the lock lookup or the role lookup raises, the supervision library is missing, or `decide` raises
- **THEN** the call is let through with no output and the failure is recorded in the error log (and, for a role that
  cannot be computed, as `allow-unknown-role` in the decision log)

### Requirement: The texts say the supervisor declares and the developer approves

The hook's deny reason, the Stop-hook remedy and the `vigilancia.md` section SHALL say that the project's supervisor
declares an exception with its reason and that it is in force only once the developer approves it
(`project-override approve`, run only on his order); the remedy SHALL say the detector registers it in `ask-queue` and
the supervisor does not register it again. No shipped paragraph about `actions_auto_allowed` SHALL say it is in force as
written or needs no approval.

#### Scenario: The remedies name both roles

- **WHEN** the hook denies an automatic workflow and the Stop hook blocks a supervisor for one
- **THEN** both reasons contain `actions_auto_allowed`, the word for supervisor and `project-override approve`

### Requirement: The supervisor's criterion is written in the skill's reference

`reference/vigilancia.md` SHALL state the criterion: no GitHub Actions for routine checks, an automatic trigger only
when what it does has no other means, the panel when the supervisor doubts whether to declare it, and the developer's
approval of each new or changed entry, registered by the detector for his final batch. The `SKILL.md` core SHALL NOT
grow for it.

#### Scenario: The criterion is in the reference, not in the core

- **WHEN** the skill's files are read
- **THEN** `reference/vigilancia.md` names `cloud-tests`, the panel, `project-override approve` and «No aprobarla» next
  to `actions_auto_allowed`, and `SKILL.md` does not mention `actions_auto_allowed`
