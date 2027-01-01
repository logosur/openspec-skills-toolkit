# subproject-configuration Specification

## Purpose

Lets one repository be supervised in several parts. The parts (subprojects) are declared only in the configuration of the
machine, and this says how each session, folder, branch and option resolves to exactly one of them, and what happens with an
unknown name. It exists so that two supervisors of one repository never depend on guessing whose a session is.

## Requirements

### Requirement: Subprojects are declared only through validated machine configuration

`global/config/supervision.json` and `DEFAULTS` in `global/scripts/lib/supervisor/settings.py` SHALL ship empty
`subprojects`. `declarations(project)` in `global/scripts/lib/supervisor/subprojects.py` SHALL validate kebab-case ids,
required relative in-repository paths, optional filters/label (default id), reserved `main` and no cross-scope overlap.

Ignore any invalid project entry whole with one warning; only main remains.

#### Scenario: Two valid declarations describe three scopes

- **GIVEN** selector `demo-repo` declares `app-web` with paths `app` and `web`, and `marketing` with path `marketing`
- **WHEN** `declarations` resolves the synthetic repository
- **THEN** the valid ids are `app-web` and `marketing`, and the available scopes are those two plus main
- **AND** there is no separate maximum-supervisors setting

#### Scenario: Empty or absent configuration is inert

- **GIVEN** the shipped configuration, an absent `subprojects` key, or an empty map
- **WHEN** `declarations` resolves any project
- **THEN** it returns no declared subprojects and emits no subproject warning

#### Scenario: Invalid id or absolute path invalidates the entry

- **GIVEN** one selector whose map also contains a valid `marketing` declaration and an `app-web` declaration with an
  uppercase id or an absolute path
- **WHEN** `declarations` validates the entry
- **THEN** it returns no declarations for that project and writes exactly one warning line for the entry
- **AND** `marketing` from that invalid entry does not become acquirable

#### Scenario: Escaping and overlapping paths invalidate the entry

- **GIVEN** declarations whose paths use `..`, whose existing symlink resolves outside the repository, or whose two
  subprojects claim `app` and `app/web`
- **WHEN** each entry is validated in a synthetic repository
- **THEN** the entire entry is ignored with one warning and only main remains

#### Scenario: Broken configuration never grants extra locks

- **GIVEN** corrupt JSON, a `subprojects` list instead of a map, or a malformed optional field
- **WHEN** the configuration is loaded through `toolkit_config.load_checked` and `declarations`
- **THEN** the behavior is the empty-map behavior and no additional lock id becomes valid

### Requirement: Project selectors use repository identity without inventing globs

`select_declaration(project)` in `global/scripts/lib/supervisor/subprojects.py` SHALL use the exact names supplied by
`projects.project_names` and the directory predicate from `projects.project_dir_matcher` in
`global/scripts/lib/supervisor/projects.py`. A trimmed selector SHALL match a repository/worktree folder name exactly or
identify the repository by real path. A selector for another or absent repository SHALL be inert. Selector glob
expansion SHALL NOT be added.

#### Scenario: Repository name matches from a worktree

- **GIVEN** an override entry keyed by `demo-repo` and a session in a linked worktree of that repository
- **WHEN** `select_declaration` runs
- **THEN** it selects the same declaration as it does in the main checkout

#### Scenario: Real path selects the same repository

- **GIVEN** an override entry keyed by the synthetic repository's real checkout path
- **WHEN** selection runs from a subdirectory or linked worktree
- **THEN** `project_dir_matcher` identifies the repository and selects that entry

#### Scenario: Other project selectors do not leak

- **GIVEN** entries for `demo-repo` and `other-repo`
- **WHEN** `demo-repo` is resolved
- **THEN** only its entry is used and no warning is emitted merely because `other-repo` is not present

### Requirement: Session membership has one deterministic precedence

Pure `resolve_membership(declaration, relative_directory, branch, explicit_assignment)` in
`global/scripts/lib/supervisor/subprojects.py` SHALL choose explicit assignment, containing declared directory, branch
prefix, then main. `session_subproject(project, session, cwd)` SHALL supply those inputs; census, hooks, gates, queue
and lifecycle SHALL use it. Assignments cannot cross repositories and SHALL NOT be rewritten automatically after a
directory or branch change.

#### Scenario: Directory resolution

- **GIVEN** `app-web` declares path `app` and a session has no explicit assignment
- **WHEN** its directory is `app/ui` inside the main checkout or a worktree
- **THEN** its subproject is `app-web`

#### Scenario: Branch prefix resolution in a worktree

- **GIVEN** `marketing` declares branch prefix `marketing/` and its paths do not contain the session directory
- **WHEN** the session's linked worktree is on branch `marketing/launch`
- **THEN** its subproject is `marketing`

#### Scenario: Explicit assignment wins over directory and branch

- **GIVEN** a session explicitly assigned to `app-web` whose directory is `marketing/site` and whose branch is
  `marketing/launch`
- **WHEN** `session_subproject` resolves it
- **THEN** the result is `app-web`

#### Scenario: Unclaimed work belongs to main

- **GIVEN** valid declarations and a session with no assignment, no containing declared path and no matching branch
  prefix
- **WHEN** membership is resolved
- **THEN** its subproject is main

#### Scenario: Configuration changes do not move a running assignment

- **GIVEN** a session explicitly assigned to main while working in `app/ui`
- **WHEN** a later declaration adds that path to `app-web`
- **THEN** the stored assignment remains main until a deliberate new `assign` operation
- **AND** no watcher rewrites it automatically

### Requirement: Scope options reject unknown ids without changing state

`resolve_supervision(directory, subproject=None, session=None)` in
`global/scripts/lib/supervisor/projects.py` and the parser built by `build_parser` in
`global/scripts/lib/supervisor/cli.py` SHALL accept `main` or a valid declared id wherever a subproject option is
supported. An unknown id SHALL exit 2, print `main` and all valid ids, and leave locks and assignments untouched.
Without the option, scope SHALL come from an existing session assignment and then the session directory under D3.

#### Scenario: Unknown id lists valid choices

- **GIVEN** `demo-repo` declares `app-web` and `marketing`
- **WHEN** `acquire --subproject unknown` is invoked
- **THEN** it exits 2, its error lists `main`, `app-web` and `marketing`, and no lock file is created

#### Scenario: Explicit main selects the existing scope

- **GIVEN** the same repository with a live `app-web` lock
- **WHEN** a main supervisor invokes `acquire --subproject main`
- **THEN** the option selects main rather than `app-web`; acquisition then follows only the main lock's state
