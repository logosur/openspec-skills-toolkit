# subproject-membership Specification

## Purpose

Says which sessions, helpers, watcher signals, questions and cloud runs belong to each supervisor of a repository. It exists so
that a supervisor counts, asks, closes and releases only what is its own, and never a session of a sibling or the sibling
itself.

## Requirements

### Requirement: Explicit session assignment is shared supervision state

New `cmd_assign` and `assign_session` in `global/scripts/lib/supervisor/subprojects.py`, registered by
`cli.build_parser`, SHALL implement `assign --session <id> --subproject <id|main>` for the `--dir` repository. Store
assignments atomically by `base_key`, accept local or CLI ids and validate before writing. `session_subproject` SHALL
read them. `lock.cmd_beat` SHALL implicitly assign `--mailbox` and `--closer` helpers to the beaten lock.

#### Scenario: Supervisor assigns a root-opened worker

- **GIVEN** a session opened at the `demo-repo` root would otherwise resolve to main
- **WHEN** its supervisor assigns it to `app-web`
- **THEN** subsequent census, gate and queue resolution for either its local or CLI id returns `app-web`

#### Scenario: Helper registration assigns the helper implicitly

- **GIVEN** a live `marketing` lock and a questions or closer session not previously assigned
- **WHEN** the owner registers it with `beat --mailbox` or `beat --closer`
- **THEN** the helper belongs to `marketing` without a separate assign command

#### Scenario: Assignment rejects another repository

- **GIVEN** an assignment record associated with `demo-repo`
- **WHEN** the same session id is examined in an unrelated repository
- **THEN** it grants no membership there and D3 continues with that repository's directory and branch evidence

### Requirement: A lock's owner and helpers belong to its scope

`subprojects.scope_resolver` SHALL resolve the owner and the questions, closing and reports sessions of a lock to that
lock's scope, after an explicit assignment and before directory and branch. A session that two locks register belongs to
the live one (among equals, the first in file-name order).

#### Scenario: A root-opened supervisor belongs to the scope of its lock

- **GIVEN** the live `app-web` lock is owned by a session opened at the `demo-repo` root that was never assigned
- **WHEN** `sessions`, `sessions --all-subprojects` and `open` run for `main`, `marketing` and `app-web`
- **THEN** the session appears only in the `app-web` census, where `--all-subprojects` names it `app-web`, and never in
  the census of `main` or `marketing`

### Requirement: Census and open sessions are partitioned by membership

`collect_sessions`, `open_sessions`, `cmd_sessions` and `session_line` in
`global/scripts/lib/supervisor/census.py`, plus `lock.cmd_open`, SHALL retain repository sessions as today and then
filter by D3 for a scoped project. A normal census contains only its scope. `sessions --all-subprojects` disables only
that filter and adds a `subproject` text column and JSON field; scoped JSON rows expose their resolved scope.

#### Scenario: A session of app-web is absent from marketing's census

- **GIVEN** one session assigned to `app-web`, one to `marketing`, and one unclaimed main session
- **WHEN** `sessions` and `open` run for `marketing`
- **THEN** neither the `app-web` nor main session appears
- **AND** the same `app-web` session appears in its own census

#### Scenario: All-subprojects is a diagnostic view

- **GIVEN** the same three sessions and three live locks
- **WHEN** `sessions --all-subprojects --json` runs
- **THEN** all three rows appear and each names `app-web`, `marketing` or main
- **AND** no session is duplicated because it has both local and CLI ids

#### Scenario: Unscoped repository lookup remains available

- **GIVEN** a configured repository
- **WHEN** the original `projects.resolve` and repository-wide pause inspect it
- **THEN** they can still obtain every session without changing the scoped supervisor's census

### Requirement: Closing and release cannot consume a sibling's sessions

`closable.py::closable_report`, `closing.py::closer_pending`, `closing.py::cmd_wait_closer` and
`lock.py::cmd_release` under `global/scripts/lib/supervisor/` SHALL use only the scope's census, helper ids and scoped
state. Holds, caches, closer announcements and release checks use the scoped key. A closer registered in a lock SHALL
resolve that lock even when its cwd is the repository root.

#### Scenario: App-web is not closable by marketing's closer

- **GIVEN** an idle, otherwise closable `app-web` worker and a live `marketing` closer
- **WHEN** `closable`, `closer_pending` and the closer Stop path run for `marketing`
- **THEN** the worker is absent from candidates, cache, announcements and Stop reasons

#### Scenario: One scope can release while another still works

- **GIVEN** a busy `marketing` worker and no open main workers or main helpers
- **WHEN** the main owner releases its lock
- **THEN** main's release decision does not list or block on that `marketing` worker
- **AND** the release does not remove the `marketing` lock

#### Scenario: Each closer receives only its own work

- **GIVEN** registered closers for `app-web` and `marketing`, both at the repository root
- **WHEN** each runs `wait-closer`
- **THEN** lock registration selects the correct scoped lock and each watcher reports only that scope's closable sessions

### Requirement: A supervisor is never closable by another scope

`closable.closable_report` and `backlog.idle_block` SHALL leave a supervisor of another scope out of a scope's closable
candidates, cache, closer announcements and Stop reasons: a session that owns or ever owned a lock of another scope, or
titled as the supervisor of another scope with no lock registering it. A supervisor titled for the caller's own scope
stays a candidate. (Limits of the release history: see design D3.)

#### Scenario: A root-opened sibling supervisor is not closable by main

- **GIVEN** the live `app-web` lock is owned by a session opened at the repository root and never assigned, idle for hours
- **WHEN** `closable` and the closable cache run for `main`, `marketing` and `app-web`
- **THEN** that session is a candidate of none of them

#### Scenario: A session that owned another scope is not closable by a sibling

- **GIVEN** a `marketing` supervisor whose lock was released, recorded in `closed/<key>--marketing.json`, and a sibling lock of `main`
- **WHEN** `closable` runs for `main` and `app-web`
- **THEN** neither that session nor its recorded questions session is a candidate

#### Scenario: A supervisor with no lock is closable only by the scope it is titled for

- **GIVEN** an idle session titled as the `marketing` supervisor, under `marketing/`, that no lock registers and nothing
  assigns, and an idle session titled as the repository's root supervisor, also unregistered
- **WHEN** `closable` runs for `main`, `marketing` and `app-web`
- **THEN** the first is a candidate of `marketing` only and the second of `main` only, while an ordinary idle worker of
  `main` still is

#### Scenario: A session that owns a live lock of another scope is not closable by its assigned scope

- **GIVEN** the owner of the live `marketing` lock is explicitly assigned to `app-web`
- **WHEN** `closable` runs for `app-web` and `main`
- **THEN** that session is a candidate of neither

### Requirement: Stop and question gates select the session's own lock

`lock.lock_containing`, `session_roles.session_role`, `ask_gate.ask_gate_decide` and `hook.hook_decide` under
`global/scripts/lib/supervisor/` SHALL propagate session identity and select its D3 scoped lock after repository
containment. A sibling lock alone SHALL NOT supervise the session. Owner Stop reasons, closable/backlog work and helper
handling SHALL come only from the selected scope.

#### Scenario: Marketing gates do not claim an app-web session

- **GIVEN** an `app-web` worker with its own live lock and a separate live `marketing` lock
- **WHEN** `session_role`, the ask gate and Stop hook process the worker
- **THEN** they select the `app-web` lock, never the `marketing` key or mailbox

#### Scenario: A sibling lock alone does not supervise main

- **GIVEN** only an `app-web` lock is alive and an unclaimed main session asks a question
- **WHEN** `session_role` and the ask gate run
- **THEN** the main session is not classified as supervised by `app-web`; existing free-session rules apply

#### Scenario: Owner Stop reasons stay in scope

- **GIVEN** the `marketing` supervisor has an armed watcher and `app-web` has unfinished work
- **WHEN** the Stop hook evaluates the `marketing` owner
- **THEN** no reason is generated from `app-web` sessions, backlog, closable cache or mailbox

### Requirement: Watcher signals and heavy-job observations are scoped without changing slots

`watch.wait_events`, `watch.cmd_wait`, `watch.allidle_line` and `closable.write_closable_cache` SHALL compute NEW, GONE,
WAITING, HUNG, CUT, CLOSABLE, ALLIDLE and related session signals from the scoped census and scoped key.
`machine_queue.heavy_events` and `heavy_job_items` in `machine_queue.py` SHALL classify a job's recorded cwd with the same
membership rule when a supervisor watcher consumes it. No heavy-job queue, pool, priority or slot implementation SHALL
change.

#### Scenario: Another scope's new session does not wake the watcher

- **GIVEN** a `marketing` supervisor with a stable scoped census
- **WHEN** a new `app-web` session appears
- **THEN** its watcher emits no NEW, status or closable event for that session

#### Scenario: Idle accounting is per lock

- **GIVEN** main is idle while `app-web` has a busy worker
- **WHEN** main and `app-web` watchers evaluate ALLIDLE
- **THEN** each uses only its own activity and its own scoped announcement state

#### Scenario: Heavy-job resources remain shared

- **GIVEN** jobs from two subprojects waiting in the existing machine queue
- **WHEN** either watcher reads the queue
- **THEN** each reports only its own scoped job events while both jobs continue to use the unchanged shared slots

### Requirement: Cloud ownership uses the same scope before an action

`cloud.cloud_rows`, `cmd_cloud` and `cloud_owned_target` in `global/scripts/lib/supervisor/cloud.py` SHALL classify cloud
sessions by explicit D3 assignment, then advertised branch prefixes, then main, and SHALL filter the listing and holds by
the scoped key. `cloud-archive` and `cloud-send` SHALL refuse a target outside the caller's scope. A cloud session with no
assignment or matching branch SHALL belong to main rather than being guessed from its title.

#### Scenario: App-web cloud work is invisible to marketing

- **GIVEN** an active cloud session explicitly assigned to `app-web` and a live `marketing` lock
- **WHEN** `cloud` runs for `marketing`
- **THEN** that session is absent and cannot be targeted by marketing's `cloud-send` or `cloud-archive`

#### Scenario: Unknown cloud ownership fails to main

- **GIVEN** a cloud session of the repository with no assignment and no declared branch-prefix match
- **WHEN** scoped cloud rows are built
- **THEN** main sees it and declared subprojects do not
