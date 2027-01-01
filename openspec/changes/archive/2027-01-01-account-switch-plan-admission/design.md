# Design: Account-switch plan and quota admission

## Plan and quota source
`account-switch` reuses its existing `cli_profile()` and `usage()` helpers (the same OAuth profile and cached
`/api/oauth/usage` source shared with `usage-watch` and `fallback-mode`). When either the plan or the 5-hour usage
reading is unavailable, admission fails safe by treating the destination account as a low-cap plan. On non-low-cap
plans (such as Max) with a valid usage reading, or when `resume_admission.enabled` is `false`, all sessions are
admitted immediately as before.

## Wave admission in `account-switch`
- `admit_resume(event)` runs during `claim()` and `cmd_mine()`.
- On low-cap plans, pending non-remote sessions are ordered with supervisors first (`kind == "watcher"` or active
  `supervisor-lock` roles) and admitted in waves of at most `first_wave_max` (default 2), spaced by `wave_every_min`
  (default 10).
- Once 5-hour utilization reaches `stop_at_five_hour_pct` (default 60), no new wave is opened.
- Non-admitted sessions are marked `resume_deferred: true` with `resume_why: "cupo"`. They remain listed in `mine` and
  `brief` as «aplazada: cupo» and are skipped as differences by `audit_resumed()`.
- `event["admission"]` persists `{enabled, low_cap, plan, five_hour_pct, checked_at, wave, wave_at, pct_blocked,
  admitted, admitted_cli}` so other components can read it without network calls.

## `supervisor-lock revive` integration
`account-switch` exposes `revive_admission_cap(now_ts)`. When an account switch occurred within the last 30 minutes on
a low-cap plan (or without a usage reading), `revival.cmd_revive()` caps the planned targets to `first_wave_max` (or 0
when 5-hour usage is at or above `stop_at_five_hour_pct`) and restores deferred entries in `revive.json`.

## Cold-start stopped-task hold in `fallback-gate`
In `global/hooks/fallback-gate`, `UserPromptSubmit` checks `cold_start_stopped_task_decision()` when fallback mode is
not active. During `resume_admission.cold_start_min` (default 15) after a switch to a low-cap plan, a prompt containing
both `<task-notification` and `<status>stopped</status>` for a session not in `event["admission"]["admitted"]` or
`admitted_cli` is journaled to `held-switch-<event_id>.jsonl` and blocked so it does not open a cold-cache turn. Once
`account-switch` admits the session, subsequent notices pass through.
