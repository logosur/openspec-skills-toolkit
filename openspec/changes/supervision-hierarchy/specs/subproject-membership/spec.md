## MODIFIED Requirements

### Requirement: A supervisor is never closable by another scope
`closable.closable_report` and `backlog.idle_block` SHALL leave a supervisor of another scope out of the closable
candidates, cache, closer announcements and Stop reasons of every scope but `main`. The root SHALL have as a candidate a
supervisor of any scope whose mission is closed, or that owns no live lock. A supervisor that owns a live lock with an open
mission SHALL be a candidate of nobody. One that is asleep by order SHALL be a candidate of nobody.

#### Scenario: A root-opened sibling supervisor is not closable by main
- **GIVEN** the live `app-web` lock is owned by a session opened at the repository root, with an open mission, idle for hours
- **WHEN** `closable` and the closable cache run for `main`, `marketing` and `app-web`
- **THEN** that session is a candidate of none of them

#### Scenario: A session that owned another scope is not closable by a sibling
- **GIVEN** a `marketing` supervisor whose lock was released, recorded in `closed/<key>--marketing.json`, and still open
- **WHEN** `closable` runs for `main` and `app-web`
- **THEN** it and its recorded questions session are candidates of `main` and not of `app-web`

#### Scenario: A supervisor with no lock is closable only by the scope it is titled for
- **GIVEN** an idle session titled as the `marketing` supervisor that no lock registers and nothing assigns
- **WHEN** `closable` runs for `main`, `marketing` and `app-web`
- **THEN** it is a candidate of `marketing` and of the root, and not of `app-web`

#### Scenario: A session that owns a live lock of another scope is not closable by its assigned scope
- **GIVEN** the owner of the live `marketing` lock, with an open mission, is explicitly assigned to `app-web`
- **WHEN** `closable` runs for `app-web` and `main`
- **THEN** that session is a candidate of neither

#### Scenario: Its mission is closed and it still has the lock
- **GIVEN** the owner of the live `marketing` lock with its mission closed
- **WHEN** `closable` runs for `main`
- **THEN** it is a candidate, and its line says to release the lock with `--handover` first

#### Scenario: Asleep by order
- **GIVEN** a released supervisor in a scope the project declares asleep
- **WHEN** `closable` runs for `main`
- **THEN** it is not a candidate

### Requirement: Census and open sessions are partitioned by membership
`collect_sessions`, `open_sessions`, `cmd_sessions` and `session_line` in `global/scripts/lib/supervisor/census.py`, plus
`lock.cmd_open`, SHALL retain repository sessions and then filter by D3 for a scoped project other than `main`. The census
of `main` SHALL contain every session of the repository, each with its scope. `sessions --all-subprojects` gives any scope
that same view; scoped JSON rows expose their resolved scope.

#### Scenario: A session of app-web is absent from marketing's census
- **GIVEN** one session assigned to `app-web`, one to `marketing`, and one unclaimed main session
- **WHEN** `sessions` and `open` run for `marketing`
- **THEN** neither the `app-web` nor main session appears
- **AND** the same `app-web` session appears in its own census

#### Scenario: The root has the three
- **GIVEN** the same three sessions
- **WHEN** `sessions` and `open` run for `main`
- **THEN** the three appear once each, with `app-web`, `marketing` and `main` as their scope

#### Scenario: All-subprojects is a diagnostic view
- **GIVEN** the same three sessions and three live locks
- **WHEN** `sessions --all-subprojects --json` runs
- **THEN** all three rows appear and each names `app-web`, `marketing` or main
- **AND** no session is duplicated because it has both local and CLI ids

#### Scenario: Unscoped repository lookup remains available
- **GIVEN** a configured repository
- **WHEN** the original `projects.resolve` and repository-wide pause inspect it
- **THEN** they can still obtain every session without changing the scoped supervisor's census

### Requirement: Watcher signals and heavy-job observations are scoped without changing slots
`watch.wait_events`, `watch.cmd_wait`, `watch.allidle_line` and `closable.write_closable_cache` SHALL compute their session
signals from the census and key of their scope; for `main` that is the whole project, as findings and missions (H16) and
without the end of each turn (H25). `heavy_events` and `heavy_job_items` in `machine_queue.py` SHALL classify a job's cwd
with the same membership rule. No heavy-job queue, pool, priority or slot implementation SHALL change.

#### Scenario: Another scope's new session does not wake the watcher
- **GIVEN** a `marketing` supervisor with a stable scoped census
- **WHEN** a new `app-web` session appears
- **THEN** its watcher emits no NEW, status or closable event for that session

#### Scenario: A new session of a scope and the root
- **WHEN** a session without a mission appears in `app-web`
- **THEN** the watcher of the root gives it as a finding, and nothing when it has a mission inside its deadline

#### Scenario: Idle accounting is per lock
- **GIVEN** `marketing` is idle while `app-web` has a busy worker
- **WHEN** their watchers evaluate ALLIDLE
- **THEN** each uses only its own activity and its own scoped announcement state, and that of the root counts both as its own

#### Scenario: Heavy-job resources remain shared
- **GIVEN** jobs from two subprojects waiting in the existing machine queue
- **WHEN** either watcher reads the queue
- **THEN** each reports only its own scoped job events while both jobs continue to use the unchanged shared slots
