# subproject-locks Specification

## Purpose

Gives each subproject its own lock, registry and closed state, so several supervisors of one repository can work at once and
none can take the place of another. A repository that declares no subprojects behaves exactly as before.

## Requirements

### Requirement: Lock identity permits independent supervisors only for distinct scopes

`new_owner`, `cmd_acquire`, `cmd_reclaim` and `Store.path` in `global/scripts/lib/supervisor/lock.py`, with
`projects.resolve_supervision`, SHALL keep main's repository key and use `<key>--<id>` for a subproject. The record's
`subproject` is null for main and the id otherwise; a missing legacy field means main. Only another session acquiring
the same live scope gets `HELD`/exit 3; staleness stays per lock.

#### Scenario: Two declarations allow three concurrent locks

- **GIVEN** `demo-repo` declares `app-web` and `marketing`, and three distinct live supervisor sessions
- **WHEN** they acquire main, `app-web` and `marketing` respectively
- **THEN** all three acquisitions succeed and the three scoped keys coexist
- **AND** the main key is byte-for-byte the key that `projects.resolve` returned before this change

#### Scenario: A second supervisor of the same subproject gets HELD

- **GIVEN** a live `app-web` lock owned by session A
- **WHEN** session B acquires `app-web`
- **THEN** it exits 3 and prints `HELD <base-key>--app-web`
- **AND** the main and `marketing` locks remain acquirable and unchanged

#### Scenario: Staleness is judged per lock

- **GIVEN** a stale `app-web` lock and a live main lock
- **WHEN** another session acquires `app-web`
- **THEN** today's stale/reclaim rules apply to `app-web` without treating main's heartbeat as its own

#### Scenario: A legacy lock is main

- **GIVEN** a lock record created before this change with no `subproject` field
- **WHEN** a repository with declarations reads it
- **THEN** it owns only main and is not treated as owning every declared subproject

### Requirement: Every lock command operates on the resolved scope

`cmd_status`, `cmd_list`, `cmd_beat`, `cmd_release`, `cmd_reclaim` and `beat_owner` in
`global/scripts/lib/supervisor/lock.py`, plus `projects.cmd_project` and `cli.build_parser`, SHALL preserve the scoped
key. Heartbeat, title, pause, helper, reclaim and release writes require that exact lock's owner and never modify a
sibling. `list` retains every repository and shows configured lock scopes in text and JSON.

#### Scenario: Beat refreshes only its own lock

- **GIVEN** three live locks in `demo-repo`
- **WHEN** the `marketing` owner beats with a new phase and round
- **THEN** only `<base-key>--marketing` changes heartbeat, phase and round
- **AND** main and `app-web` keep their prior records

#### Scenario: A sibling cannot release or reclaim another scope

- **GIVEN** live main and `app-web` locks
- **WHEN** the main session tries to release or reclaim `app-web` without owning it
- **THEN** the command refuses with the existing not-owner/HELD behavior and the `app-web` record remains intact

#### Scenario: Status and project identify the selected scope

- **GIVEN** live main and `app-web` locks
- **WHEN** `status --subproject app-web --session <app-owner>` and `project --subproject app-web` run
- **THEN** status reports `MINE` for the scoped key and project reports the scoped key, subproject and registry
- **AND** a main owner querying `app-web` is not reported as its owner

#### Scenario: List shows all three supervisors

- **GIVEN** main, `app-web` and `marketing` locks are alive
- **WHEN** `list --json` runs
- **THEN** it returns three lock records with null, `app-web` and `marketing` scopes respectively
- **AND** no record is discarded because another lock has the same repository checkout

### Requirement: Registry and closed state are isolated by lock

`projects.cmd_registry_dir` in `global/scripts/lib/supervisor/projects.py`, `lock.new_owner`, `lock.cmd_release` and
`watch.registry_big_line` in `global/scripts/lib/supervisor/watch.py` SHALL keep main's existing registry directory and
closed-history key, and SHALL use `<checkout>/.claude/context/supervisor/<id>/` plus the scoped lock key for a declared
subproject. A custom `--registry` SHALL remain explicit and scoped to the lock being acquired or resumed.

#### Scenario: Registries do not overwrite each other

- **GIVEN** two declared subprojects and no custom registry argument
- **WHEN** main, `app-web` and `marketing` acquire and write their supervisor registries
- **THEN** main uses today's directory and each declared subproject uses its own id-named child directory

#### Scenario: Release history remains attributable

- **GIVEN** main and `app-web` both complete authorized releases
- **WHEN** their release entries are written
- **THEN** they use distinct scoped history keys and retain the releasing scope's mailbox

### Requirement: No declarations means byte-compatible behavior

`projects.resolve_supervision`, `lock.status_line`, `lock.with_age`, `lock.cmd_list`, `projects.cmd_project` and
`census.session_line` under `global/scripts/lib/supervisor/` SHALL preserve existing lock ids, paths, titles, roles,
exit codes and output when no valid subprojects exist. Internal scope fields SHALL be omitted from legacy output shapes;
only explicit subproject views expose them.

#### Scenario: Same lock id and HELD response

- **GIVEN** a synthetic repository using the shipped empty map and one live supervisor
- **WHEN** another session runs `acquire` without a subproject option
- **THEN** the lock filename and key equal today's values and the command returns the same `HELD` line and exit 3

#### Scenario: Same titles and command output shapes

- **GIVEN** the same unconfigured repository with owner, questions and closer sessions
- **WHEN** titles, `status`, `list`, `project` and `sessions` run
- **THEN** their title strings, existing text fields and existing JSON keys equal the pre-change fixtures
- **AND** no scope column or scope key appears in those legacy outputs

#### Scenario: Same census and gate ownership

- **GIVEN** unconfigured checkout and worktree sessions
- **WHEN** census, `session_role`, Stop and ask gates resolve them
- **THEN** every session belongs to the one existing main supervisor exactly as before
