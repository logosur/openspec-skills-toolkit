# Proposal: Account-switch plan and quota admission

## Why
On 2026-12-13, switching to a Pro-plan account after two idle days triggered 28 sessions and 412 model calls in four
minutes (12.7 M cold-cache tokens), exhausting the 5-hour quota to 100 % before fallback mode activated. Most of the
spend came from stopped-task notifications (52 %), `reanimar-supervisoras` (19 %), account-switch resume messages
(8 %), supervisor revival messages (7 %), and `account-switch-resume` (7 %).

Developer decision: «Sí, cámbiala» — make post-switch resumption respect the destination account's plan and 5-hour
quota.

## What Changes
- Add `resume_admission` configuration to `global/config/account-switch.json` (`enabled`, `low_cap_plans`,
  `first_wave_max`, `wave_every_min`, `stop_at_five_hour_pct`, `cold_start_min`).
- Gate non-remote session resumption in `global/scripts/account-switch` by destination plan and 5-hour usage (reusing
  `cli_profile()` and `usage()`), admitting waves of up to `first_wave_max` (supervisors first), pausing new waves at
  `stop_at_five_hour_pct`, treating missing usage readings as low-cap, keeping deferred sessions visible as
  «aplazada: cupo» in `mine`/`brief`, and excluding them from `audit` differences.
- Route `supervisor-lock revive` (`global/scripts/lib/supervisor/revival.py`) through the same admission cap when an
  account switch occurred within the last 30 minutes.
- Extend `global/hooks/fallback-gate` (`UserPromptSubmit`) to hold `<task-notification>` with
  `<status>stopped</status>` during `cold_start_min` after a switch to a low-cap plan for sessions not yet admitted by
  `account-switch`.
- Document the quota admission in `global/rules/cambio-de-cuenta.md`.
