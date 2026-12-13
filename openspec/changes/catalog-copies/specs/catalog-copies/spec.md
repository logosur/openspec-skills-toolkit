## ADDED Requirements

### Requirement: R1 — A file of a copy is judged by the toolkit's history
For each catalog path of the source commit the command SHALL classify the project's file as `current`, `outdated`,
`adapted`, `missing` or `unsafe`, comparing its blob with the source and with every blob that same path had in the
history reachable from the source commit. Content the toolkit never had at that path SHALL be `adapted`.

#### Scenario: An old copy
- **GIVEN** a path with the contents A, B and C in three commits and a project whose file is A
- **WHEN** `plan` runs
- **THEN** the file is `outdated`

#### Scenario: An adapted copy
- **GIVEN** a project whose file is A with one line changed
- **WHEN** `plan` runs
- **THEN** the file is `adapted`

#### Scenario: The same content at another path
- **GIVEN** a project whose file holds what another catalog path once had, and that this path never had
- **WHEN** `plan` runs
- **THEN** the file is `adapted`

#### Scenario: A version from another branch of the toolkit
- **GIVEN** a project whose file is a version that only another branch of the toolkit had
- **WHEN** `plan` runs
- **THEN** the file is `adapted`, and it is `outdated` with `--history-ref` naming that branch

#### Scenario: The working tree of the toolkit is dirty
- **GIVEN** uncommitted changes in a catalog file of this repository
- **WHEN** `plan` runs
- **THEN** the result is the one of the commit, as if those changes were not there

### Requirement: R2 — Only what the project never touched is written
`apply` SHALL write `outdated` files, and `missing` files of a unit the project has, and SHALL NOT write, delete or
rename any other file. A unit with an `adapted` or `unsafe` file SHALL be left whole and listed as `held`.

#### Scenario: A clean unit
- **GIVEN** a command and its skill, both `outdated`
- **WHEN** `apply` runs
- **THEN** both have the content of the source and a second `apply` writes nothing

#### Scenario: A held unit
- **GIVEN** an `outdated` command whose skill of the same name is `adapted` in the same tree
- **WHEN** `apply` runs
- **THEN** neither changes and the unit is listed as `held` with the adapted file

#### Scenario: The two trees are independent
- **GIVEN** a skill `adapted` in `.claude` and `outdated` in `.cursor`
- **WHEN** `apply` runs
- **THEN** only the `.cursor` one is written

#### Scenario: A new file of a skill the project has
- **GIVEN** a skill folder with an `outdated` `SKILL.md` and without a file the source added later
- **WHEN** `apply` runs
- **THEN** both are written

#### Scenario: A skill the project does not have
- **WHEN** `apply` runs without `--with-new`
- **THEN** it is counted and not written; with `--with-new` it is written in the trees where the project already has
  catalog files

#### Scenario: A retired file
- **GIVEN** a file with content the toolkit once had, at a path the source no longer has
- **WHEN** `apply` runs
- **THEN** it is listed as `retired` and stays as it was

### Requirement: R3 — It writes only where it was told, and never loses work
`apply` SHALL write only under the folders given with `--target`, SHALL refuse a folder that is not the top of a git
working tree, that belongs to this repository or that has an operation in progress, and SHALL leave as `busy` any unit
with uncommitted changes. It SHALL NOT follow symlinks, stage, commit, switch branches or push.

#### Scenario: No target
- **WHEN** `apply` runs without `--target`
- **THEN** it exits 2 and nothing is written

#### Scenario: Uncommitted changes
- **GIVEN** an `outdated` skill with one of its files modified back to another old version and not committed
- **WHEN** `apply` runs
- **THEN** the unit is `busy` and nothing in it changes

#### Scenario: Git cannot say what is pending
- **GIVEN** a target where `git status` fails
- **WHEN** `apply` runs
- **THEN** the target is refused and nothing is written in it

#### Scenario: A file edited while the command runs
- **GIVEN** a file that changes after it was judged and before it is written
- **WHEN** `apply` reaches it
- **THEN** it stays as it was edited, it is listed as an error and the exit code is 1

#### Scenario: A link inside the copy
- **GIVEN** `.claude/skills/<name>` is a symlink to a folder outside the project
- **WHEN** `apply` runs
- **THEN** nothing is written through it and the unit is listed as `held`

#### Scenario: A refused target does not stop the others
- **GIVEN** a target in the middle of a merge and a clean one
- **WHEN** `apply` runs with both
- **THEN** the clean one is updated, the other is named with its reason, and the exit code is 1

#### Scenario: Git is left as it was
- **WHEN** `apply` writes in a project
- **THEN** its branch, its last commit and its index are the same as before

### Requirement: R4 — The result can be read by a person and by a program
`list`, `plan` and `apply` SHALL print one line per repository with its counts, then the units that were held or busy
and why, and with `--json` the same data as one JSON document.

#### Scenario: JSON of a plan
- **WHEN** `plan --json` runs on a project with one clean and one held unit
- **THEN** the document names the source commit, the target, the files it would write and the held unit with its reason

### Requirement: R5 — The export command uses it
`/exporta-spec` (command and skill, in both trees, and its Cursor rule) SHALL use this command, SHALL NOT depend on a
script of another repository and SHALL keep the rule that nothing is committed in the projects.

#### Scenario: A machine without the other repository
- **GIVEN** a machine that only has this repository
- **WHEN** `/exporta-spec` is followed
- **THEN** it can list the copies and update the ones the person names
