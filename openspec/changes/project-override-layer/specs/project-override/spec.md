## ADDED Requirements

### Requirement: A project declares its own adaptation inside its repository

A project SHALL be able to change how a piece treats it by writing a JSON object in
`<project>/.claude/toolkit-override/<piece>.json`. The file SHALL be looked for in the working tree of the directory
asked about and then in the main checkout of its repository. Outside a repository, the nearest ancestor below the home
directory that has the folder SHALL be the project; the home directory itself SHALL never be a project. A project
without the folder SHALL be treated exactly as before this change.

#### Scenario: A linked worktree reads the main checkout's file

- **GIVEN** a repository whose main checkout has an untracked `.claude/toolkit-override/cloud-tests.json` with
  `{"excluded": true}` and a linked worktree without that file
- **WHEN** a piece asks for `cloud-tests` / `excluded` from the linked worktree
- **THEN** the answer is true

#### Scenario: The working tree wins over the main checkout

- **GIVEN** the same repository and a linked worktree whose own file says `{"excluded": false}`
- **WHEN** a piece asks from that worktree
- **THEN** the answer is false

#### Scenario: The home directory is never a project

- **GIVEN** a `.claude/toolkit-override/` folder directly in the home directory
- **WHEN** a piece asks from a folder below home that is neither a repository nor has the folder
- **THEN** the piece gets its default

### Requirement: Three classes of keys

Every key a project may set SHALL belong to exactly one class, listed in one table in the library and printed by
`project-override keys`. A `restrict` key (the project asks for less than the machine allows) and a `declare` key (the
project describes itself) SHALL be in force as soon as the file says so. A `grant` key (the project asks for more than
the machine allows) SHALL be in force only while the file is approved.

#### Scenario: A restriction needs no approval

- **GIVEN** an unapproved `supervision.json` with `{"deploy_excluded": true}`
- **WHEN** the supervision asks whether deploys are pre-authorised in that project
- **THEN** the project counts as excluded

#### Scenario: A grant without approval is absent

- **GIVEN** an unapproved `agent-model-gate.json` with `{"exempt": true}`
- **WHEN** the gate decides on a subagent without an explicit model in that project
- **THEN** it denies exactly as in a project without the file

### Requirement: Approval is the machine owner's and is bound to the content

`project-override approve --note <text>` SHALL record the SHA-256 of each approved file in the machine's state, keyed by
the real path of the main checkout and the piece, and SHALL refuse a blank note and a file with problems. Any change of
the file's bytes SHALL withdraw the approval until it is approved again. `revoke` SHALL forget it. The repository SHALL
never be able to approve itself: the record lives outside it.

#### Scenario: Editing an approved file withdraws the grant

- **GIVEN** an approved `mail-send-gate.json` with `{"exempt": true}`
- **WHEN** one byte of the file changes
- **THEN** the grant is no longer in force and `project-override show` says it needs approval

#### Scenario: Approval without a reason is refused

- **WHEN** `project-override approve --note ' '` runs
- **THEN** it exits 2 and records nothing

### Requirement: A wrong file counts as absent

An unknown piece, an unknown key, a value of the wrong shape, content that is not a JSON object, a file over 256 KiB
and a link whose target leaves the project SHALL each count as absent for the affected file or key. The library SHALL
never raise: the piece gets its default. `project-override check` SHALL list every such problem and exit 1.

#### Scenario: A string where a boolean is expected

- **GIVEN** `cloud-tests.json` with `{"excluded": "yes"}`
- **WHEN** a piece asks for the flag
- **THEN** the answer is false and `check` names the key and exits 1

#### Scenario: A link out of the project

- **GIVEN** `.claude/toolkit-override/supervision.json` as a symbolic link to a file outside the project
- **WHEN** a piece asks for any of its keys
- **THEN** the piece gets its default

### Requirement: The pieces read the project's override next to the machine's config

Every piece that has a machine key selecting single projects SHALL also honour the project's own key for it, as mapped
in the library's table of machine keys (`project-override keys` and `machine` print both sides). The machine key SHALL
keep working unchanged, and a project without the file SHALL be decided exactly as before.

#### Scenario: A gate exemption declared by the project

- **GIVEN** an approved `agent-model-gate.json` with `{"exempt": true}` in a project the machine's `exempt_paths` does not list
- **WHEN** the gate decides on a subagent without an explicit model in that project
- **THEN** it allows it

#### Scenario: A project excluded by the machine only

- **GIVEN** a project without the folder, named in the machine's `excluded_projects` of `fallback-mode`
- **WHEN** a fallback run is queued for it
- **THEN** it is refused as before

#### Scenario: A routine profile declared by the project

- **GIVEN** an approved `routines.json` declaring profile `report`, and a routine of that project that lists it
- **WHEN** the routine's permissions are resolved
- **THEN** the profile's allow rules are included, and a routine of another project that lists `report` gets nothing from it

### Requirement: A project's declaration never removes what the machine denies

Where a project's table is combined with the machine's under the same name, allow rules of an approved file SHALL
replace the machine's, while deny rules and lifted denies SHALL add up. A `restrict` key SHALL never remove a deny the
machine attached.

#### Scenario: A project redefines the denies of a machine profile

- **GIVEN** a machine profile with one deny rule and an unapproved project file declaring another deny for the same name
- **WHEN** the routine's permissions are resolved
- **THEN** both deny rules apply

### Requirement: The repository's own subprojects replace the machine's entry

A repository's own non-empty `subprojects` object SHALL be used instead of the machine's entry for that repository,
not merged with it, by the supervision and by `ask-queue`.

#### Scenario: The project's subprojects replace the machine's

- **GIVEN** a machine entry declaring subproject `a` for a repository, and the repository's own file declaring `b`
- **WHEN** the supervision lists its subprojects
- **THEN** it lists `b` and the implicit `main`, not `a`

### Requirement: Exclusion from the cloud alone does not open local app builds

Declaring `cloud-tests` / `excluded` SHALL keep the project's code out of the cloud as written. Building apps on the
machine, which the machine otherwise forbids, SHALL additionally require that file to be approved, and the refusal
SHALL say what to approve.

#### Scenario: Declared and not approved

- **GIVEN** an unapproved `cloud-tests.json` with `{"excluded": true}`
- **WHEN** an app build is attempted locally in that project
- **THEN** the cloud refuses the project's code and the local build is still denied, naming `project-override approve`

#### Scenario: Approved, then edited

- **GIVEN** the same file approved
- **WHEN** the build is attempted, the file is then edited, and the build is attempted again
- **THEN** the first build is allowed and the second is denied

### Requirement: The machine's project entries can be listed

`project-override machine` SHALL list every entry of the installed config that selects one project (per the library's
table of machine keys) with the project file and key it belongs in, SHALL change nothing, and SHALL exit 0 with a
missing or corrupt config.

#### Scenario: A corrupt config piece

- **GIVEN** an installed config piece that is not valid JSON
- **WHEN** `project-override machine` runs
- **THEN** it exits 0 and lists what the other pieces hold
