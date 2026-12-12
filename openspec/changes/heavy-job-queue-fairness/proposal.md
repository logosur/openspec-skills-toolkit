# Proposal — heavy-job-queue-fairness

## Why

The developer's order: «quiero que audites a todas los proyectos activos y encuentres la causa de que todo lo que están
haciendo tarde tanto […] Quiero al menos un 50% más de eficiencia, rendimiento y optimización que repercuta en
resultados disponibles el doble de rápido».

An audit of one machine (4 cores, 16 GB, about 8 projects sharing it) read 227 detached `heavy-job` jobs over 61 hours.
Its conclusion: work is slow because almost everything that has to be tested goes through a local queue of two
«build and tests» slots, and one job holds both slots for long stretches. Measured:

- 84 % of the time of a local test job is queue. Non-ML jobs ran 7.5 min (median) and waited 27.2 min (median), 75.5
  min (p75), 219.8 min (p90): 26.0 h running against 139.6 h waiting.
- One ML job of weight 2 held both slots at once for at least 44 % of the 61 hours; 64 % of everyone else's waiting
  coincided with it.
- That job also held its slots while it waited for memory: its command starts with a bounded
  `heavy-job memory --need 20 --wait`, inside the slot.
- 40 short jobs (under 3 min of real run time) waited 54.1 h in total to run 35 minutes, while the three slots of the
  «rest» group were free.
- 48 jobs were stopped by their own session while still queued (median after 21 min, p90 64 min) and requested again
  later: 20.7 h of queue position thrown away.
- systemd-oomd killed 12 test jobs in the period; 11 were that ML job, which relaunched and took the queue again.

Nothing in `heavy-job` today stops one job from monopolising a group, lets a short job past long ones, keeps a turn
across a re-request, or keeps the slots free while a job waits for memory inside them. And the tool keeps too little
history to measure any of this: the audit needed throw-away scripts.

## What Changes

- **R1 — No slot while waiting for memory.** `run|hold --need-memory PCT` makes the memory verdict of `heavy-job
  memory` an admission rule, checked before the slots are claimed. Inside a live job, `heavy-job memory --wait` no
  longer waits: it answers once (WAIT exits 75 at once) and points to `--need-memory`. The PreToolUse gate denies a
  `heavy-job run|hold -- … heavy-job memory … --wait` line with the same hint.
- **R2 — A short lane.** `run --short` sends an eligible job (weight 1, not ml, emulator, render or e2e, not `hold`)
  to a third lane with its own slot (`short_slots`, 1) and queue. A short job that overstays `short_max_s` (300) is
  stopped (exit 80, new) and its command key loses `--short` for `short_ban_h` (24); later `--short` requests of that
  key go to the normal queue. Short jobs pass the same memory and pressure admission as the build-and-tests group.
- **R3 — No monopoly of a group.** In the build-and-tests group: (a) a waiter that has waited `pass_after_min` (10)
  may start ahead of an earlier waiter that cannot start now (its weight does not fit, or its own memory rule or need
  fails) and ahead of a waiter that would take every slot; (b) an earlier waiter that has waited `reserve_after_min`
  (45) is reserved: nobody passes it any more, so its own wait is bounded; (c) a `run` job that has held every slot of
  its group for `full_pool_hold_max_min` (30) while somebody waits gives back all slots but one and keeps running
  (demotion); nothing is killed.
- **R4 — A re-request keeps its turn.** A job that left a queue unadmitted (signal, `heavy-job stop`, `--max-wait`, a
  dead ticket) leaves a tombstone keyed by repository, pool, weight and argv. The same key requested again within
  `keep_turn_window_min` (60) gets its original arrival back, once per tombstone and at most `keep_turn_max_restores`
  (3) times, never ahead of a developer-priority ticket and never ahead of active projects if its project is paused.
- **R5 — Measured for ever.** A durable, rotated history ledger of every job (attached, held and detached): queued,
  admitted, demoted, overstay, cancelled, ended. A read-only `heavy-job report` gives, per group, kind and project,
  wait and run time (median, p75, p90), each job's share of slot-hours, jobs cancelled while queued, turns kept and
  lost, and jobs killed by systemd-oomd (from the user journal). `report --simulate` replays the window's workload
  under the old and the new policy.
- **Acceptance.** With the same workload, the median wait of non-ML jobs is at most half of today's. It is checked
  offline by replaying a workload of the audit's shape through the queue policy (a pure module) under both policies;
  the live report is the evidence afterwards.
- **Registry.** A new behaviour contract `heavy-jobs` registers the existing promises this change touches and the new
  ones, so none can regress quietly.

## Capabilities

### New Capabilities

- `heavy-job-queue-fairness`: memory waits outside the slots, the short lane, bounded pass-by with reservation and
  demotion, kept turns, the history ledger and `heavy-job report`.

### Modified Capabilities

- `machine-queue-fairness`: its requirement that fairness never changes arrival order or a job's weight is rewritten
  to allow exactly the bounded exceptions of this change (pass-by, kept turn, demotion), keeping memory admission and
  the developer-only priority as they are.

## Impact

- Code: `global/scripts/heavy-job` (run, hold, memory, status, detached runner, new `report`), new
  `global/scripts/lib/heavy_job_policy.py` (pure queue decisions and the simulator) and
  `global/scripts/lib/heavy_job_history.py` (ledger, folding, journal reading), `global/hooks/heavy-job-gate` (one
  denial), `global/modules/heavy-jobs.yaml` (`files:`), `global/config/heavy-job.json` (new keys).
- Docs: the heavy-job docstring, `global/rules/trabajos-pesados.md`.
- Tests: new `scripts/toolkit/tests/pieces/test_heavy_job_policy.py`, `test_heavy_job_history.py`,
  `test_heavy_job_short.py`, `test_heavy_job_fairness.py`, `test_heavy_job_report.py`,
  `test_heavy_job_dev_priority.py`; new classes in `test_heavy_job_memory.py` and `test_heavy_job_gate.py`; the sandbox
  defaults in `scripts/toolkit/tests/__init__.py` and the list `LooseScriptProtectionTest` checks. No existing test is
  edited to pass.
- Registry: new `scripts/toolkit/behaviors/heavy-jobs.yaml`.
- Out of scope: moving the ML job out of the shared queue, cloud recipes for projects without one, unloading the
  machine (the audit's measures 1, 3, 4, 5, 6); `global/rules-detail/` (a machine file, not in this repository).
