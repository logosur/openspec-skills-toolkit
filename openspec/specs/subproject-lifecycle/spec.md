# subproject-lifecycle Specification

## Purpose

Keeps every supervisor of a repository alive on its own: the watchdog, the revival, the account switch, the reserve mode and
the nudges treat each lock as a supervisor, while a pause still covers the whole repository. Without this, bringing one
supervisor back hid that a sibling had stopped.

## Requirements

### Requirement: Watchdog, revival and unattended tracking treat each lock as a supervisor

`watchdog.cmd_watchdog`, `revival.dead_supervisors`, `revival.cmd_revive` and
`unattended.unattended_supervisors` under `global/scripts/lib/supervisor/` SHALL persist by scoped lock key and never
coalesce by repository or `base_key`. Alerts, retries and revive text SHALL target that lock's owner and scoped title.
Repository pause and machine fallback SHALL suppress every scoped supervisor as their existing rules require.

#### Scenario: Revival wakes each lock's supervisor

- **GIVEN** dead owner processes and old heartbeats for main, `app-web` and `marketing` locks
- **WHEN** `revive --plan --json` runs with account usage available
- **THEN** it returns three targets with three distinct scoped keys and the corresponding owner ids

#### Scenario: Retry and alert state do not collide

- **GIVEN** a dead `app-web` owner and a healthy `marketing` owner
- **WHEN** watchdog and revival record incidents
- **THEN** app-web attempts/alerts use only `<base-key>--app-web` and do not mark marketing dead, revived or exhausted

#### Scenario: Missing mailbox warnings are per lock

- **GIVEN** main and `app-web` have registered mailboxes while `marketing` has none past its grace period
- **WHEN** the watchdog runs
- **THEN** only marketing produces NOMAILBOX and its notice names the marketing scoped title

### Requirement: Account-switch resume includes every supervisor and its own helpers

`supervisor_locks`, `lock_roles`, `mailbox_ids`, `stopped_sessions`, `pending_sessions` and `steps` in
`global/scripts/account-switch` SHALL retain one owner/closer/mailbox role per scoped lock and SHALL NOT deduplicate them
by repository. `questions_text` and `unanswered_ids` SHALL use only the question ids addressed to that scope's mailbox.
Each stopped supervisor or closer SHALL receive watcher restoration instructions appropriate to its own scoped lock.

#### Scenario: Three stopped supervisors are all listed

- **GIVEN** fresh main, `app-web` and `marketing` locks whose processes stopped during an account switch
- **WHEN** `stopped_sessions` builds the resume list
- **THEN** it contains three watcher-kind rows, one for each owner

#### Scenario: Questions sessions keep separate pending ids

- **GIVEN** questions sessions for `app-web` and `marketing`, each with a different asked entry
- **WHEN** pending resume sessions and their messages are built
- **THEN** each questions session receives only its own ids and no repository-wide merge occurs

#### Scenario: Closing sessions are not collapsed into one role

- **GIVEN** a stopped closer for each of two subprojects
- **WHEN** lock roles and resume rows are built
- **THEN** both closer ids survive and each is told to rearm its own `wait-closer`

### Requirement: Project pause covers the entire repository and resumes every supervisor

`snapshot`, `cmd_pause`, `cmd_free`, `to_wake` and `cmd_resume` in `global/scripts/project-pause` SHALL use one
repository marker recording every scoped lock. Pause suppresses every watcher/prompt; free protects every owner/mailbox;
resume includes every active supervisor. New markers carry a supervisor collection. The legacy singular `supervisor`
field remains readable as main-only history and needs no migration.

#### Scenario: Pause covers every supervisor of the repository

- **GIVEN** live main, `app-web` and `marketing` locks with busy or watching sessions
- **WHEN** the developer's authorized `project-pause pause` runs for `demo-repo`
- **THEN** one repository marker records all three supervisors and pause checks suppress all three
- **AND** none is treated as active merely because its scoped key differs from the marker key

#### Scenario: Free preserves every supervisor and questions session

- **GIVEN** a paused repository with three owners and three registered mailboxes
- **WHEN** `cmd_free` evaluates idle desktop processes
- **THEN** every one of those helper/owner roles is kept according to the existing pause rules, not only main's

#### Scenario: Resume wakes all supervisors that worked

- **GIVEN** a marker recording active main, `app-web` and `marketing` supervisors
- **WHEN** `to_wake` and authorized resume build the event
- **THEN** all three owner ids appear once with the repository resume text

#### Scenario: An old marker remains readable

- **GIVEN** a pre-change marker with only the singular `supervisor` field
- **WHEN** status, free or resume reads it
- **THEN** that supervisor is treated as main and no migration or synthetic extra supervisor is invented

### Requirement: Fallback hand-off and outcome reporting are per lock

`desktop_decision` and `prompt_decision` in `global/hooks/fallback-gate` SHALL keep notice/hold/hand-off budgets
independent per scoped session. `watch.hold_while_fallback` and `fallback_end_details` in
`global/scripts/lib/supervisor/watch.py` SHALL key episode markers by lock and filter run worktrees/held sessions by D3.
Each `FALLBACK_END` contains only its lock's outcomes. Machine state, run dispatch and heavy-job limits stay unchanged.

#### Scenario: Every supervisor receives one hand-off notice

- **GIVEN** machine fallback episode 7 and three live scoped supervisors
- **WHEN** each makes its first desktop tool call
- **THEN** each gets its own one-time notice and hand-off budget; noticing one does not consume another's budget

#### Scenario: Fallback end details are partitioned

- **GIVEN** completed runs from app and marketing worktrees and held sessions assigned to different locks
- **WHEN** the app-web watcher emits FALLBACK_END
- **THEN** it lists only app-web runs and held sessions
- **AND** marketing's watcher can independently list its own outcomes

#### Scenario: Episode state is not duplicated per repository

- **GIVEN** the same machine-wide fallback episode seen by three locks
- **WHEN** each watcher starts and ends its scoped wait
- **THEN** each has its own marker but all read the same authoritative episode; no per-subproject provider mode is created

### Requirement: Session nudges do not collapse supervisors of one repository

`find_stuck`, `due`, `describe` and `cmd_stuck` in `global/scripts/session-nudge` SHALL preserve distinct candidates for
scoped lock owners and helpers and resolve any lock-dependent role through D3. Repository checkout or project name SHALL
NOT be a deduplication key. Existing cooldown, pause, fallback and question-mailbox exclusions SHALL apply to the matched
scope without hiding a different lock's candidate.

#### Scenario: Two stopped supervisors remain two candidates

- **GIVEN** idle, cut supervisors owning `app-web` and `marketing` locks in one repository
- **WHEN** `find_stuck` evaluates their equivalent synthetic transcripts
- **THEN** both session ids remain candidates with independent state and neither suppresses the other

#### Scenario: A questions exclusion is scoped

- **GIVEN** a questions session registered to `app-web` and a stuck ordinary `marketing` worker
- **WHEN** the nudger scans them
- **THEN** the registered app-web mailbox is skipped as before and the marketing worker is still evaluated on its own
  transcript rather than skipped by a shared repository title
