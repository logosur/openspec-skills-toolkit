# project-override Specification

## Purpose

Let each project declare its own adaptation of the toolkit inside its repository (`.claude/toolkit-override/<piece>.json`), with keys that restrict, describe, are decided by the project's supervisor, grant something only while the machine's owner has approved that exact file, or grant something entry by entry once he has approved each entry, so the toolkit never names a project.

## Requirements

### Requirement: Keys the project's supervisor decides

A key of class `decide` SHALL be an operational decision of the project's supervisor, written with its reason. It
SHALL be in force as soon as the file says so, without the owner's approval. `project-override keys` SHALL print its
class, and `project-override show` SHALL mark it in force and SHALL say `no approval needed` for a file whose keys need
none.

#### Scenario: A file with no granting key needs no approval

- **GIVEN** an unapproved `supervision.json` with only `deploy_excluded`
- **WHEN** `project-override show` runs
- **THEN** the file says `no approval needed` and the key says `in force`

### Requirement: Keys granted entry by entry

A key of class `grant-each` SHALL be a list the project's supervisor declares, each entry with its reason, and each
entry SHALL be in force only once the machine's owner approved it: `project-override approve` SHALL record, next to the
file's digests, the digest of every entry of such a key, and an entry SHALL be in force when its digest was approved
or when the exact approved bytes are unchanged. `project-override approve --entry <name>` SHALL record only the named
entries and SHALL leave the approval of the file's bytes and grants as it was. The key SHALL be left out of the file's grants digest, so that adding,
changing or removing an entry never withdraws the approved entries or the file's other grants; a new or changed entry
SHALL wait. The entries a project already declared when this class was introduced SHALL stay in force without an
approval: the library SHALL record a machine-wide cutoff the first time it runs, and the first time it sees a project
SHALL keep the digests of the entries of a file modified at or before that cutoff, once and never again. A baseline
that cannot be read SHALL keep nothing and SHALL NOT be overwritten. `revoke` SHALL forget the project's baseline as
well. `project-override show` SHALL say, per entry, whether it is in force (approved by the owner, or declared before)
or waits for the owner's approval.

#### Scenario: A new entry waits until the owner approves it

- **GIVEN** a past cutoff and a `supervision.json` declaring `actions_auto_allowed` with one valid entry
- **WHEN** `actions_auto_allowed` is read, then the owner runs `project-override approve` and it is read again
- **THEN** the first read finds no entry in force and `show` says the entry waits for the owner's approval; the second
  finds it in force

#### Scenario: An entry declared before keeps working

- **GIVEN** a `supervision.json` declaring one valid entry, modified before the cutoff the library records at its first
  run
- **WHEN** `actions_auto_allowed` is read
- **THEN** the entry is in force with no approval recorded, and a second entry added later waits

#### Scenario: Approving one entry approves nothing else

- **GIVEN** an approved `supervision.json` with `free_messages`, rewritten with `free_messages` changed and two new
  entries
- **WHEN** the owner runs `project-override approve --entry <first> supervision`
- **THEN** the first entry is in force, the second still waits and the changed `free_messages` is still not approved

#### Scenario: A new entry never withdraws what was approved

- **GIVEN** an approved `supervision.json` with `free_messages` and one approved entry
- **WHEN** another entry is added
- **THEN** `free_messages` and the first entry stay in force and only the new entry waits

### Requirement: Editing a decided key keeps the approval of the other keys

`project-override approve` SHALL record, next to the SHA-256 of the bytes, a digest of the file's content and a digest
of its content without its `decide` and `grant-each` keys. An approval SHALL stay in force when the bytes are unchanged,
or when the content changed only in those keys; any other edit, a formatting-only one included, SHALL withdraw it. An approval
recorded before this requirement SHALL be upgraded the first time it is read with its file unchanged.

#### Scenario: Declaring a workflow keeps an approved grant

- **GIVEN** an approved `supervision.json` with `{"free_messages": true}`
- **WHEN** the file is rewritten with an added valid `actions_auto_allowed` entry
- **THEN** `free_messages` is still in force

#### Scenario: Changing the grant withdraws it

- **GIVEN** the same approved file
- **WHEN** `free_messages` changes, or only the formatting of the file changes
- **THEN** `free_messages` is not in force and `show` says it needs approval

#### Scenario: An approval recorded before keeps working and is upgraded

- **GIVEN** an approval entry with only `sha256` of the current bytes of a `supervision.json` with `free_messages`
- **WHEN** a piece reads `free_messages`, and the file is then rewritten adding a valid `actions_auto_allowed` entry
- **THEN** both reads find `free_messages` in force

#### Scenario: Returning to the approved content in another format withdraws the grant

- **GIVEN** an approved `supervision.json` with `{"free_messages": true}`, to which the supervisor added a valid
  `actions_auto_allowed` entry and then removed it by rewriting the file with other formatting
- **WHEN** `free_messages` is read
- **THEN** it is not in force (a formatting-only edit needs a new approval), and it is again in force if the exact
  bytes that were approved are restored

### Requirement: A digest that cannot be computed never approves

The content digests SHALL be computable for any text a JSON file can hold, a lone surrogate included, with the same
canonical form for every text that was encodable. For a file whose digests cannot be computed no content-digest match
SHALL ever count as an approval.

#### Scenario: A lone surrogate in a reason does not break the approvals

- **GIVEN** an approved `supervision.json` with `free_messages` and an entry whose `why` has a lone surrogate
- **WHEN** `approve`, `show` and `check` run and a decided key of the file changes
- **THEN** none of them fails with a traceback, the entry is a problem of the file (not text), and `free_messages`
  stays in force

### Requirement: Approvals are never lost by a read or a failed write

The approvals file SHALL be written only by an explicit `approve` or `revoke` of the owner, or by the upgrade of a legacy
entry that was found in it. A file that cannot be read SHALL never be written over, and every write SHALL be atomic
(temporary file in the same folder, then replace) under the same lock.

#### Scenario: A failed read never empties the approvals

- **GIVEN** a legacy approval entry, and a second read of the approvals file that fails after the first one saw it
- **WHEN** the upgrade of the legacy entry runs
- **THEN** the approvals file keeps exactly the bytes it had; a broken or unreadable file is never rewritten by a read,
  and an explicit `approve` keeps a broken file aside before starting a new one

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
