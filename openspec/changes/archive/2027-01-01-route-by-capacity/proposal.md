# Proposal — route-by-capacity

## Why

`cloud-tests request` never looks at the machine that asks. When the project's runner is busy, or the account is out of
usage, the answer is QUEUED, also on a machine with free slots, and the rules forbid running the suite there because «the
cloud has a queue». One runner takes one run at a time, so a suite of 90 seconds waits behind one of 40 minutes. Measured
in four projects over three days: between 41 % and 62 % of the runs waited more than two minutes, with means from 10 to
127 minutes, while a free runner starts one in about a minute.

Two things in `heavy-job` had the same effect. The number of slots was fixed by hand and read once by each waiter: that
is corrected apart, as a direct fix (`fix/waiters-see-slot-changes`). And the CPU escape stays shut while any long job
holds a slot, also one that uses almost no CPU.

## Current and expected behaviour

| Situation | Today | After this change |
|---|---|---|
| The runner is free | the cloud | the same |
| The cloud would queue the run and this machine has room | QUEUED | it runs here at once |
| The cloud would queue it and there is no room here | QUEUED | QUEUED, and every minute it is looked at again |
| The cloud cannot launch a runner | LAUNCH_FAILED | it runs here if there is room |
| CPU above its limit for 20 minutes, one light job in a slot | nobody starts | one job starts |
| The runner of the project is busy | the run waits for it | another runner takes it, up to `runners_max` |
| A run cut by the limit returns to the queue, and newer code already asked for the same suite | it goes first | it is superseded |
| A job in a slot uses almost no CPU | it takes the whole place | it leaves its place, up to `quiet_extra_slots` |

## What Changes

- **Recipe key `here`**, per suite and in `affected`: the command that runs the suite on a developer's machine. Without it
  nothing changes: a suite that needs a shared database, fixed ports or a container must not declare it.
- **`request` decides with what it measures.** When the cloud does not take the run now and the suite has `here`, it asks
  `heavy-job` for immediate admission. Admitted: the suite runs here. Not admitted: the run stays in the cloud queue, its line
  says why, and each pass of the pump asks again, with the slots and the load of that moment.
- **A result from here is honest.** It counts only if the code was the same before and after. A run that could not
  finish goes back to the cloud queue once, in its place. A red is told at once, with its log, and not reused. It is never a
  proof to publish. Newer code of the same branch replaces it.
- **Setting `here` of the machine** (`auto`, `off`, `when-queued`). `auto` is `when-queued` where the threads and the memory give
  `heavy-job` more than one job at once, and `off` on a smaller machine.
- **The CPU escape of `heavy-job` counts what the jobs really use**, not that they exist, and is only for who waits in the
  queue.
- **Several runners per project**, as many as there are runs, up to `runners_max` (3). Replaying the 463 cloud runs of three days
  with the rest unchanged, the mean wait goes from 12.7 minutes with one runner to 2.0 with two and 0.7 with three. Sending the
  short ones first gives 9.4 with one runner and nothing more with three, so the order stays as it is.
- **The queue forgets what nobody needs**: a run that returns to the queue gives way to a newer one of its suite and branch, and one
  whose branch moved on while nobody waits for it expires as `outdated`.
- **A job that hardly uses the processor does not take a place from the others.** Measured: two of three slots held for an hour by
  jobs that used 27 % and 0 % of one thread, with four waiting.
- `wait` no longer exits 0 for a state it does not know.
- `check` names the suites without `here`; `status` compares the wait in both places.

## Scope

Included: `cloud-tests`, the CPU escape of `heavy-job`, their config pieces, the rule, the supervision skill's texts, the
behaviour contracts and their tests.

Excluded: app builds, emulators, renders and load tests (never here); sending short runs first; running a suite in a copy of the
checkout; trying this machine before a free cloud; adding `here` to the recipe of other projects (each one
decides it in its own repository). This repository adds it to its own, as the first user.

## Impact

`global/scripts/cloud-tests`, `global/scripts/heavy-job`, `global/config/{cloud-tests,heavy-job}.json`,
`global/rules/trabajos-pesados.md`, `global/skills/supervisa-sesiones/`, `scripts/toolkit/behaviors/`, `README.md`.
Projects without `here` see no difference in `request`.
