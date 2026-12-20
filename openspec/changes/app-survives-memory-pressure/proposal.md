# Proposal — app-survives-memory-pressure

> **Created:** 2026-12-20, after the developer asked why the supervision process died twice. The diagnosis was made
> before this change and is summarised in `design.md` («Facts»); this change writes the fix.
> **Status:** PROPOSED. Documentation only; nothing is implemented. Tasks 0.x are feasibility probes that must run
> first: the requirements that depend on them are HYPOTHESIS until they pass, and each says which task settles it.
> **Related, not edited:** `memory-guard` (jobs in their own scopes, admission by pressure, staggered revival, samples,
> the opt-in oomd preference while a job runs), `app-relaunch` (the app comes back by itself),
> `account-switch-plan-admission` (resume waves on small plans), `fallback-switch-resume`, `memory-wait-audit`
> (`heavy-job memory --need`), `session-recycling`, `status-report-session`.

## Why

On two consecutive days the user-level OOM killer (`systemd-oomd`) killed the desktop app's whole scope: every session,
every supervisor, their background tasks and their Remote Control links died at once. `app-relaunch` brought the app
back within minutes both times, as designed, but the work in flight was lost and every session had to be woken again.

The changes already applied did not prevent it, for reasons the diagnosis made concrete:

1. **The app is still the obvious victim.** Every session process, its MCP servers and everything it starts outside
   `heavy-job` live in the app's own scope. That scope held most of the user's memory and had the highest pressure
   among more than seventy candidates, so oomd picked it first. The oomd preference that `memory-guard` added is only
   applied while a heavy job runs, and it was not in effect at either kill.
2. **Nothing paces mass wakes as a whole.** The first kill came after an account switch woke about forty sessions
   within minutes (each with its MCP servers) and, within the hour, the end of a fallback episode released all the
   held work at once. The second came right after a project left an episode and started its real checks, among them a
   stack of containers. Each waker has its own pacing (Remote Control notices, small-plan resume waves, revival), but
   the resume of a switch on a large plan, the end of an episode and the work it unleashes have none, and the
   pacings do not add up to one budget.
3. **Containers are invisible to the killer.** With the native Docker engine, container processes run in the system
   slice, outside the user's service cgroup that oomd monitors: they raise the pressure but can never be picked, so
   the pick falls on the user's cgroups, and the app is the biggest one.
4. **The globs that name the app miss part of it.** After a relaunch the app's helper processes stay in the launcher's
   scope, and a dock launch may use another desktop id in the scope name; neither matches the default globs, so the
   samples under-count the app and the preference would not cover it.
5. **The death is found out afterwards.** The relaunch is logged, but nothing records that oomd was the cause, tells
   anyone, or shows it in the status reports.

## What Changes

- **The app's cgroups are found by process.** Every leaf cgroup under the user's service that holds a process of the
  app binary counts as the app, whatever its name; the globs stay as an extra source. `status`, `samples` and the oomd
  preference use that set, and a leftover cgroup of a dead app instance is reported, never protected.
- **Each session in a scope of its own (opt-in).** A `SessionStart` hook moves the session's process tree (the
  per-session wrapper, the CLI and its MCP servers) into a transient scope of its own under the app slice, so oomd
  sees one candidate per session instead of one app with everything inside. It fails open and is idempotent. When the
  app instance that started a session is gone, its session scope is stopped by its exact unit name. An optional
  `MemoryHigh` per session throttles a runaway session before it starves the rest.
- **A permanent preference for the app, only when it is safe (opt-in).** A new mode keeps `avoid` on the app's own
  cgroups and the desktop shell at all times, re-applied after every relaunch, but only while no session process lives
  inside the app's cgroups; otherwise it behaves as today and says why.
- **One machine-wide budget for cold wakes (opt-in).** `heavy-job wake-admit` grants wakes of sessions that have no
  live process from one ledger: at most N per window, each grant only if `heavy-job memory --need` passes for the wakes
  still warming up plus the new ones, and a cool-down after an oomd kill. The account-switch resume (every plan), its
  Remote Control notices, the end of a fallback episode (staggered across projects), the wake of the sessions an
  episode held (new `supervisor-lock wake-next`), revival and Remote Control wakes all draw from it. The message gate
  refuses a cold wake sent without a grant. A deferred session is never dropped.
- **Container starts wait for memory (opt-in).** `ddev start|restart`, `docker compose up` and `docker run` launched
  by a session go through `heavy-job run --kind stack`, which waits for a configurable share of the RAM.
- **The kill is visible.** `app-relaunch` records the cause of each disappearance from the user journal (oomd or
  unknown, never guessed), sends one desktop notification per oomd kill, and shows the last kills in `status`; every
  memory sample keeps the units oomd killed since the previous one; the revival text, the watchdog notice and section 3
  of the status reports say it in plain words.
- **Config.** New keys in the `heavy-job` and `app-relaunch` pieces, all off or neutral in the toolkit; percentages and
  counts only; no machine or project named.

## Capabilities

### New Capabilities

- `app-survives-memory-pressure`: the app's cgroups by process, per-session scopes and their memory ceiling, the
  conditional permanent oomd preference, the machine-wide cold-wake budget and its callers and gate, the memory
  admission of container starts, and the record and report of oomd kills.

### Modified Capabilities

None as a delta. `memory-guard`, `app-relaunch` and `account-switch-plan-admission` are not archived, so there is no
base spec to modify; with every new option off they behave exactly as today (requirement «Off restores today's
behaviour»). Where a new option supersedes a decision of those changes (memory-guard D6), `design.md` says so.

## Impact

- `global/scripts/heavy-job` (app cgroups, `session-scope`, `oom-avoid` mode, `wake-admit`, `wakes`, `sample`,
  `samples`, kind `stack`), `global/scripts/lib/heavy_job_classifier.py`, `global/hooks/heavy-job-gate`, a new hook
  `global/hooks/session-scope`, `global/settings/hooks.heavy-jobs.json`, `global/config/heavy-job.json`,
  `global/contracts/heavy-job.yaml` and a new `global/contracts/session-scope.yaml`, `global/modules/heavy-jobs.yaml`.
- `global/scripts/app-relaunch`, `global/config/app-relaunch.json`, `global/contracts/app-relaunch.yaml`.
- `global/scripts/account-switch`, `global/config/account-switch.json`, `global/rules/cambio-de-cuenta.md`.
- `global/scripts/lib/supervisor/` (`watch.py`, `revival.py`, `memory_gate.py`, `rc.py`, `watchdog.py`, `reports.py`,
  `report_render.py`, `cli.py`, a new `wake_budget.py` client; the existing `wakes.py` is the watcher's journal and is
  not touched), `global/hooks/cross-project-message-gate`, the supervision
  skill references `modo-reserva.md`, `vigilancia.md`, `piezas-opcionales.md` and `cambios.md`.
- `global/rules/trabajos-pesados.md`, `README.md`.
- Tests: new and extended files under `scripts/toolkit/tests/pieces/` (listed in `tasks.md`).
- Nothing needs root. Root-level oomd settings (limit, duration, monitoring the system slice) stay outside the toolkit:
  open decision in `design.md`.

## Non-goals

- Generating memory pressure on the laptop to prove any of this. Behaviour under real pressure is measured by the
  samples after the owner turns the options on, or in the cloud if a probe there proves feasible (task 0.4).
- Changing how much work runs at once (pauses, slots): that stays the developer's lever.
- Gating deliveries the app makes by itself (a task notification, a session the developer opens): they cannot be held
  before the process starts (design F9).
- Restoring background tasks or Remote Control of the sessions killed with the app: existing paths (revival, Remote
  Control wakes) do it, now paced.
