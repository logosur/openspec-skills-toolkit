# subproject-work Specification

## Purpose

Divides the work of one repository among its supervisors: which OpenSpec changes belong to each one, and how commands that
integrate take turns so that two of them never change the main branch at the same time. Their sessions can still write to
each other as sessions of one project.

## Requirements

### Requirement: OpenSpec changes partition by path, slug glob and main

New pure `change_owner(declaration, change_directory, slug)` in
`global/scripts/lib/supervisor/subprojects.py` SHALL choose containing declared path, then first matching `changes`
glob, then main. `backlog_items`, `backlog_state` and `cmd_backlog` in `global/scripts/lib/supervisor/backlog.py`
SHALL retain source directories, discover declared nested OpenSpec trees and return only scoped work/parks.
`backlog_path`, `guard_refusal` and `idle_block` SHALL use the same scoped key and partition.

#### Scenario: Containing path wins over a slug glob

- **GIVEN** `app-web` declares path `app` and `marketing` declares glob `app-web-*`
- **WHEN** change `app/web/openspec/changes/app-web-ui` is classified
- **THEN** its owner is `app-web`, not `marketing`

#### Scenario: Central changes use slug globs

- **GIVEN** changes `openspec/changes/app-web-ui` and `openspec/changes/marketing-launch` in the repository root and no
  declared path contains either change directory
- **WHEN** the backlog is partitioned
- **THEN** matching globs assign them to `app-web` and `marketing` respectively

#### Scenario: Unmatched changes belong to main

- **GIVEN** root change `shared-foundations` matches no declared path or glob
- **WHEN** each supervisor lists its backlog
- **THEN** only main lists it

#### Scenario: Parks and guard work are per lock

- **GIVEN** one open change owned by `app-web` and another owned by `marketing`
- **WHEN** `app-web` parks its change and evaluates guard
- **THEN** the park is stored under the app-web scoped key, marketing still sees its own work, and neither backlog lists
  the other's item

#### Scenario: A park cannot target another scope

- **GIVEN** a `marketing` change with open tasks
- **WHEN** the `app-web` owner invokes `backlog --park` for it
- **THEN** the command reports that the change is not in app-web's open backlog and writes no park for either scope

### Requirement: Integrate serializes authorized commands per repository

`integration_lock_path` and `cmd_integrate` in `global/scripts/lib/supervisor/integration.py`, registered by
`cli.build_parser`, SHALL require caller ownership and a same-scope invoking worktree before running `<command>` under
a `base_key` `fcntl` mutex. Repository siblings serialize; unrelated repositories do not. Propagate child exit status
and always unlock. Existing authorization remains required; arbitrary command branch targets are not inferred (open
question 2).

#### Scenario: Two supervisors integrate one after the other

- **GIVEN** live `app-web` and `marketing` supervisors and two authorized commands that record start/end times
- **WHEN** both invoke `integrate` concurrently
- **THEN** both run to completion and their recorded execution intervals do not overlap
- **AND** each caller waits for the same repository lock

#### Scenario: Different repositories do not share the mutex

- **GIVEN** one supervisor in each of two unrelated repositories
- **WHEN** their integration lock paths are computed
- **THEN** the paths contain different base keys and one repository's command need not wait for the other's

#### Scenario: The invoking worktree must belong to the caller

- **GIVEN** an `app-web` supervisor invoking from a worktree whose D3 membership is `marketing`
- **WHEN** it calls `integrate`
- **THEN** the wrapper refuses before starting the command and does not modify either supervisor lock

#### Scenario: Child failure is returned and releases the mutex

- **GIVEN** an authorized command exiting 23
- **WHEN** `integrate` runs it and a sibling subsequently invokes a successful command
- **THEN** the first invocation exits 23 and the second can acquire the mutex and run

#### Scenario: The wrapper grants no new permission

- **GIVEN** a command whose integration, push or deployment is not authorized
- **WHEN** a supervisor considers `integrate`
- **THEN** the existing project and hard-limit rules still forbid it; possession of the mutex is not authorization

### Requirement: Repository siblings remain same-project message peers

`project_root`, `same_project` and `main` in `global/hooks/cross-project-message-gate` SHALL continue comparing canonical
repository roots, so a session in one subproject may write to a supervisor or worker of another subproject in the same
repository without a cross-project dialog. Scoped lock keys or labels SHALL NOT turn them into different projects.
Messages to another repository SHALL keep the existing gate behavior.

#### Scenario: App-web supervisor writes to marketing supervisor

- **GIVEN** live supervisors for two subprojects of `demo-repo`
- **WHEN** one sends an ordinary coordination message to the other
- **THEN** the same-repository shortcut allows it without requiring identical subproject ids

#### Scenario: Another repository is still cross-project

- **GIVEN** the same sender and a recipient in an unrelated repository
- **WHEN** the message gate evaluates it
- **THEN** existing confirmation/denial rules apply unchanged
