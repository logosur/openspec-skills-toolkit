## MODIFIED Requirements

### Requirement: Integrate serializes authorized commands per repository
`integration_lock_path` and `cmd_integrate` in `global/scripts/lib/supervisor/integration.py`, registered by
`cli.build_parser`, SHALL require the caller to carry a mission with a turn in use and to invoke it from the worktree of
that mission before running `<command>` under a `base_key` `fcntl` mutex. Missions of one repository serialize; unrelated
repositories do not. Propagate child exit status and always unlock, which ends the turn. Existing authorization remains
required; arbitrary command branch targets are not inferred. With `hierarchy: off` the owner of a lock is accepted as
before.

#### Scenario: Two missions integrate one after the other
- **GIVEN** two missions of one repository and two authorized commands that record start and end times
- **WHEN** the turns are granted one after the other and both invoke `integrate`
- **THEN** both run to completion and their intervals do not overlap

#### Scenario: Different repositories do not share the mutex
- **GIVEN** one mission in each of two unrelated repositories
- **WHEN** their integration lock paths are computed
- **THEN** the paths contain different base keys and neither needs to wait for the other

#### Scenario: The invoking worktree must belong to the caller
- **GIVEN** a carrier with a turn, in the worktree of another mission
- **WHEN** it calls `integrate`
- **THEN** it is refused before the command starts

#### Scenario: Child failure is returned and releases the mutex
- **GIVEN** an authorized command that exits 23
- **WHEN** `integrate` runs it
- **THEN** it exits 23, the turn ends and another mission can be granted one

#### Scenario: The wrapper grants no new permission
- **GIVEN** a command whose integration, push or deployment is not authorized
- **WHEN** a carrier with a turn considers `integrate`
- **THEN** the project's rules and hard limits still forbid it; the turn is not an authorization
