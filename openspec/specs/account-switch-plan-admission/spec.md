# account-switch-plan-admission Specification

## Purpose

TBD - created by archiving change account-switch-plan-admission. Update Purpose after archive.

## Requirements

### Requirement: Quota-based wave admission on account switch
`account-switch` MUST read the destination account's plan and 5-hour usage before admitting non-remote resume notices.

#### Scenario: Pro plan at 0% 5-hour usage
- **WHEN** the destination account is on a low-cap plan (`pro`) with 0% 5-hour usage and 4 sessions are stopped (2 supervisors, 2 workers)
- **THEN** only the 2 supervisors are admitted in the first wave
- **AND** the remaining 2 sessions are marked deferred with reason `cupo`, remain listed in `mine`/`brief` as «aplazada: cupo», and are not counted as differences by `audit`.

#### Scenario: Pro plan at 70% 5-hour usage
- **WHEN** the destination account is on a low-cap plan (`pro`) with 70% 5-hour usage (>= 60%)
- **THEN** no new wave is opened and all pending sessions are deferred with reason `cupo`.

#### Scenario: Non-low-cap plan (Max)
- **WHEN** the destination account is on a non-low-cap plan (`max`) with a valid usage reading
- **THEN** all pending sessions are admitted immediately as before, except where `account-switch-wakes` puts them in waves.

#### Scenario: Missing usage reading
- **WHEN** the usage reading or plan is unavailable
- **THEN** admission behaves like a low-cap plan (first wave capped at `first_wave_max`, supervisors first).

### Requirement: Supervisor revival respects post-switch admission
`supervisor-lock revive` MUST apply the same admission cap when an account switch occurred in the last 30 minutes.

#### Scenario: Recent switch on Pro plan
- **WHEN** an account switch occurred less than 30 minutes ago on a low-cap plan
- **THEN** `supervisor-lock revive` wakes at most `first_wave_max` supervisors (or 0 when 5-hour usage >= `stop_at_five_hour_pct`).

### Requirement: Cold-start hold for stopped-task notifications
`fallback-gate` MUST hold `<task-notification>` with `<status>stopped</status>` during `cold_start_min` after a switch to a low-cap plan for unadmitted sessions.

#### Scenario: Unadmitted session receives stopped-task notification in cold-start window
- **WHEN** a session not yet admitted by `account-switch` receives `<task-notification>` with `<status>stopped</status>` within 15 minutes of a switch to a low-cap plan
- **THEN** `fallback-gate` journals the prompt and blocks it from opening a turn
- **AND** once the session is admitted by `account-switch`, subsequent notifications pass through.
