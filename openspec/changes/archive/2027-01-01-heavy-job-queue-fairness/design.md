# Design — heavy-job-queue-fairness

Marks: **FACT** (read in the code at the cited place, in a man page, or measured by the audit), **INFERENCE** (follows
from facts, not observed), **UNKNOWN** (not measured; a task or the report says how it will be known). Line numbers are
those of `global/scripts/heavy-job` at the base of this branch unless another file is named. The measured machine is
described only as «4 cores, 16 GB, about 8 projects»; the toolkit names no machine and no project.

## Facts

### The queue today

- **FACT (head-of-line):** `wait_for_turn` (3188–3278) lets only the oldest live waiter probe the slots: with anybody
  ahead (`waiters_ahead`, 678–702) the reason is `queue` and the waiter sleeps (3207–3209). The docstring states it as
  the point of the design (124–141): «a big job cannot be overtaken».
- **FACT (admission holds the head, not the slots):** the head locks its slots (`probe_slots`, 527–551), runs
  `admission_block` (1580–1609; settle, then memory threshold × weight, only while another heavy job runs) and, for the
  cpu pool, `pressure_block` (3232–3234); when any of them blocks, it closes the fds again (3247–3248) and keeps
  waiting. So today's built-in memory rule already waits **without** holding a slot, but it blocks everybody behind the
  head for as long as it lasts.
- **FACT (the explicit memory wait runs inside the slot):** `heavy-job memory --need P --wait` (`cmd_memory`, 3097) is
  a separate command. Typed as the first step of the command a `run` wraps, it runs after `claim_slots` (3338), with the
  slots held. The audit measured exactly that pattern on the monopolising job.
- **FACT (weight):** a weight above the pool size is clamped (3176–3179); a weight-n job takes the n locks all or
  nothing (`probe_slots`). Nothing ever lowers the weight of a running job.
- **FACT (who holds the slot fds):** `cmd_run` keeps the slot fds open in the wrapper for the whole run (`release`,
  3989–3991, called at 4062) and passes them to the command (`pass_fds`, 4020, or through `start_scoped`). The detached
  runner calls `cmd_run` in-process (4410–4411), so a detached job has a live wrapper too. `cmd_hold` execs (4102): no
  wrapper is left.
- **FACT (flock(2)):** «the lock is released either by an explicit LOCK_UN operation on any of these duplicate file
  descriptors, or when all such file descriptors have been closed». So the wrapper can free one slot of a running job
  with `flock(fd, LOCK_UN)`; closing its own fd alone would not, because the command keeps a duplicate.
- **FACT (pools):** two pools, cpu (`slot-<i>.lock`, `queue/` in the state dir) and light (`light/`), each with its own
  slots and FIFO (`pool_spec`, 456–468). The command decides the pool (`pool_for`, classifier 1420–1437). A light job's
  admission counts both pools, a cpu job's only the cpu pool (`admission_inputs`, 2312–2327).
- **FACT (nested):** `nested_job` (3492–3502) runs a `heavy-job run` inside the slot it already holds only when the
  job's `HEAVY_JOB_STATE` is the same pool's directory.
- **FACT (priority):** `move_to_front` (791–802) re-enqueues a ticket with a stamp older than every live waiter's;
  waiters of older code order by ticket name, so they see it first. The developer's presence is checked
  (`developer_ordered_here`, 732–747). **No test of the repository exercises `move_to_front` or `--priority-order`**
  (searched `scripts/toolkit/tests` for both): the promise is unguarded today.
- **FACT (paused projects):** `waiters_ahead` puts every active project's job before a paused project's job, whatever
  the stamps (693–702).
- **FACT (a vanished ticket keeps its stamp):** `waiters_ahead` re-enqueues a waiter whose ticket disappeared with its
  old `ts` (687–690). A ticket of a dead waiter (free flock) is deleted by whoever reads the queue (`read_queue`,
  579–612) without any record.
- **FACT (leaving the queue):** SIGTERM/SIGINT while queued ends in `stopped_while_waiting` (3410–3415): exit 76 with a
  cloud note, else `128 + signum`. `--max-wait` expiry exits 75 (3254–3266). `heavy-job stop` sends SIGTERM to a
  detached runner (4468–4476), which is the same path.
- **FACT (repository identity):** `repo_key` (3505–3519) is the git common dir, so every worktree of a repository is
  one key; the `project` field of the jsons is only the basename of the toplevel (`project_of`, 3285–3291).
- **FACT (classifier and new options):** the classifier sees through `heavy-job run|hold … -- CMD` by splitting at
  `--` (classifier 427–430 and 1205), without parsing options; new options before `--` change nothing there.

### What the tool keeps

- **FACT:** attached `run` and `hold` jobs leave no record once they end (the slot json is removed, 4061).
- **FACT:** a detached job keeps `job.json` (`requested_ts`, `kind`, `weight` as given or null, `label`, `project`,
  `argv`, `session`; 4351–4356), `runner.json` (`started`, `admitted`, ISO strings; 4396–4409), `exit.json` (`code`,
  `ended`; 4424) and its log. Those directories are pruned after `DETACHED_KEEP_DAYS` = 7 (354, `prune_detached`
  4265–4276, run at each `--detach` launch).
- **FACT:** a detached job cancelled while queued ends with `exit.json` code 143 (or 130) and `admitted` null; a job
  stopped by `--max-wait` with 75 and `admitted` null.
- **FACT (journal, read on the machine with `journalctl --user`, systemd 255):** a job killed by systemd-oomd leaves
  in the **user** journal `heavy-job-<id>.service: systemd-oomd killed N process(es) in this unit.`, then `Main process
  exited, code=killed, status=9/KILL` and `Failed with result 'signal'`. The unit result is `signal`, not `oom-kill`,
  so a unit property or `$SERVICE_RESULT` cannot tell an oomd kill from another SIGKILL; the journal line can. The
  runner dies with the unit, so no `exit.json` is written.
- **FACT:** `global/rules-detail/` does not exist in this repository; the detailed rule text lives on the machine only
  and is out of scope.

### What the audit measured (61 h, 227 detached jobs; detached jobs only)

- **FACT:** non-ML jobs: run 7.5 min median; wait 27.2 / 75.5 / 219.8 min (p50 / p75 / p90); 26.0 h running, 139.6 h
  waiting (84 % queue).
- **FACT:** one weight-2 ML job held both slots of the build-and-tests group ≥ 44 % of the period (65 % of all
  slot-hours); 64 % of the others' waiting coincided with it.
- **FACT:** 40 jobs ran under 3 min each (35 min in total) and waited 54.1 h in total, while the three light slots
  were free.
- **FACT:** 48 jobs were stopped while queued (median after 21 min, p90 64 min) and requested again later: 20.7 h of
  queue position lost.
- **FACT:** systemd-oomd killed 12 distinct test jobs (11 of them the ML job, relaunched each time).
- **UNKNOWN:** the time between a cancel and the re-request of the same job (the audit did not measure it), and
  whether the jobs ended by oomd waited for memory before or after their command started. The report records both from
  now on (D6).

## D1 — R1: no slot while waiting for memory

1. **`--need-memory PCT`** on `run`, `hold` and `run --detach` (stored in `job.json` and passed in the detached
   runner's Namespace, 4405–4409). It adds one admission rule, evaluated by the job itself where the other rules are
   (after its slots are probed, before `claim_slots`): `memory_verdict(PCT)` of `heavy-job memory` (same reserve and
   PSI limits). WAIT → reason `need-memory`, fds closed, the job keeps its place in the queue holding **no** slot.
   UNKNOWN (no verdict) counts as WAIT. The ticket carries `need` so other waiters can evaluate it (D3).
   Unlike the built-in memory rule, the declared need applies even with nothing else running: the caller said how much
   it needs, and an idle machine short of it is exactly what ends in an oomd kill (11 of 12 measured kills).
2. **Bounded:** once the job is reserved (D3), has a free slot and its declared need is not met, it waits at most
   `need_memory_max_wait_min` (30; 0 = no limit) more, whatever other rule a poll reports in between (the reason
   alternates on a busy machine, so a clock tied to the reported reason never ends); only a met need, or leaving that
   situation, restarts it; then it exits 75 with the memory audit hint of
   `heavy-job memory --help`, frees the head and leaves **no** tombstone (D5), so a relaunch does not jump back to the
   head and block the queue again.
3. **Inside a live job, `heavy-job memory --wait` does not wait.** When the caller carries a live job mark of any pool
   (`HEAVY_JOB_ID` with `HEAVY_JOB_OWNER` alive, as `nested_job` reads it), `--wait` is ignored: the verdict is printed
   once, GO exits 0, WAIT exits 75 at once, and stderr says that waiting inside a slot keeps the slot from everybody and
   names `run --need-memory`. Without `--wait`, or outside a job, `memory` is unchanged
   (`test_the_gate_treats_the_memory_check_as_light` stays true).
4. **The gate** (`global/hooks/heavy-job-gate`) denies a Bash line where a real `heavy-job run|hold … -- CMD` wraps a
   command that runs `heavy-job memory … --wait`, with the same hint. It fails open on any error.

Rejected: giving the slot back while the explicit wait runs (release with `LOCK_UN`, re-queue, re-take with the turn
kept). It would need the inner `memory` process to own the job's slot fds and its ticket, which it does not, and a
failure half-way would leave a job running with no slot. Refusing to wait is one branch and cannot lose a slot.

## D2 — R2: the short lane

- **Lane.** A third pool `short` (`pool_spec('short')`): directory `<state>/short/`, `short_slots` slots (1; 0 turns
  the lane off), its own FIFO queue, shown after the light slots. Its jobs get `HEAVY_JOB_SLOT` (they are heavy work: a
  project that reads that variable must see a heavy slot held) and `HEAVY_JOB_POOL=short`.
- **Declared:** `heavy-job run --short` (also with `--detach`). Eligible when the command's pool is cpu, the weight is
  1, the kind is not `ml`, `emulator`, `render` or `e2e`, and the command key (D5) is not banned. `hold --short` and
  `--short` with `--weight` above 1 are usage errors (exit 2). A command whose pool is light ignores `--short` with one
  stderr line (it already has its own lane). A banned key runs in the cpu queue with one stderr line, not refused, so
  an unattended caller is never broken.
- **Admission:** the build-and-tests rules (cpu threshold, cpu settle, pressure), counting the holders of the cpu and
  short pools; the cpu pool's admission counts the short holders too (`admission_inputs`). While a reserved cpu head
  (D3) is blocked by memory (threshold or declared need), no new short job is admitted (reason `reserved`), so a stream
  of short jobs cannot starve it.
- **One per repository:** a short waiter whose repository (`repo_key`) already holds a short slot waits; a later short
  waiter of another repository may start ahead of it (the cap clears within `short_max_s`).
- **Enforced:** the wrapper's wait (`wait_for_exit`) has a deadline of `short_max_s` (300) from admission. At the
  deadline it stops the whole job with `reap_job` (SIGTERM, `reap_grace_s`, SIGKILL, every marked process and the unit
  or scope), records `overstay` in the ledger, bans the key for `short_ban_h` (24) in `<state>/short/banned/<key>.json`
  and exits **80** (new; 70, 75–79, 124, 126, 127 and 130 are taken). `heavy-job wait` returns 80 for a detached one.
- **Nested:** a `heavy-job run` (any pool other than light) typed inside a live short job runs inside it, like
  `nested_job` does for its own pool; its time counts in the short deadline.
- **Why abuse does not pay:** the lane is separate capacity, so a short job overtakes nobody in the cpu queue; a long
  job sent there is killed at `short_max_s` and its key loses the lane for a day; one slot per repository.
- **INFERENCE (load):** the lane adds at most `short_slots` concurrent CPU-heavy jobs, each for at most `short_max_s`,
  on a machine that already oversubscribes 4 cores; memory and pressure admission still apply, and `nice`/cgroup
  limits are those of every job.

Rejected: lending an idle light slot to a short job (the audit saw the light slots free). A short job and a light
waiter would race for the same lock, breaking the light queue's FIFO, and the light pool's lighter admission (1.5 GiB,
20 s settle, no pressure rule) does not fit test work; a dedicated slot reuses every pool mechanism unchanged.

## D3 — R3: bounded pass-by, reservation (cpu pool only)

The queue decisions move into a pure module, `global/scripts/lib/heavy_job_policy.py`, used by `wait_for_turn` and by
the simulator (D7). Inputs: the live tickets in turn order (as `waiters_ahead` builds them, paused projects and
priority included), `now`, the pool size, the slots free now, and a callback `can_start(ticket)` that applies a
ticket's own rules (its weight against the free slots, `admission_block` with its weight, its declared need).

- **Waited:** `now − ts` of the ticket (the restored stamp for a kept turn, D5).
- **Reserved:** a ticket that has waited `reserve_after_min` (45), or that carries the developer's priority. Nobody
  passes a reserved ticket.
- **Passable:** an earlier ticket A is passable for a later ticket W when the pool is cpu, `pass_after_min` > 0, W has
  waited at least `pass_after_min` (10), A is not reserved, and either A cannot start now (`can_start(A)` false) or A's
  weight equals the pool size (a full-pool job).
- **Who probes:** W probes the slots when every ticket ahead of it is passable for it (the head has nobody ahead, as
  today). Among tickets that can start, arrival order is kept.
- **Full-pool entry:** a full-pool head F that could start does not claim while some later ticket W with
  `can_start(W)` finds F passable; W starts instead. F becomes reserved at `reserve_after_min` and then enters as soon
  as the slots drain and its admission passes.
- **Starvation bound of the passed job:** nobody starts ahead of a ticket after it has waited `reserve_after_min`
  (passing stops, and a kept turn is stamped after every reserved ticket, D5), so its wait is at most
  `reserve_after_min` plus the remaining run of the jobs that started before that moment plus the wait of the reserved
  or priority tickets already ahead of it (the same bound every waiter has today behind running jobs). Two exceptions
  that exist today stay: a later `--priority-order` ticket goes first, and an active project's job always goes before a
  paused project's job, so a paused project's ticket has no bound while active work keeps arriving.
- **Races:** two waiters may evaluate the predicate a few ms apart; the slot flocks still decide who gets which slot
  (all or nothing), so a race changes order at most, never double-books a slot. INFERENCE from `probe_slots`.
- **Cost of asking:** the process walk behind "cannot start now" is taken at the first ticket that needs it, once per
  poll. Behind a reserved ticket the answer is no without it, so those waiters walk nothing.
- **Old waiters:** a waiter of the previous version keeps strict head-of-line; it is never passed by a reserved rule it
  does not know, and new waiters may pass it under the rules above when it cannot start.
- The light pool and the short lane keep their FIFO (the short lane only has the per-repository exception of D2).

Defaults are in minutes and the existing tests work in seconds, so `QueueTest::test_weight_two_waiter_is_not_overtaken_
by_a_later_weight_one` (the later job waits 1.5 s, far below `pass_after_min`) stays true **unchanged**; so do the
other `QueueTest` and `WeightTest` cases.

## D4 — R3: demotion of a full-pool job that holds the group

- In `wait_for_exit`, a `run` job (attached or detached) whose weight equals its pool size n ≥ 2 checks every
  `DEMOTE_POLL_S` (30 s; `$HEAVY_JOB_DEMOTE_POLL` for tests): when it has held all n slots for
  `full_pool_hold_max_min` (30; 0 = off) and the pool's queue has a live ticket, the wrapper calls `flock(LOCK_UN)` and
  closes its fd on every slot but its first, removes those slots' jsons, rewrites the remaining json with
  `weight: 1`, `demoted_from: n`, `demoted_at`, and records `demoted` in the ledger and the interventions log. Once per
  job. The command keeps running and is never signalled.
- The command still has open duplicates of the released lock files (no lock on them). `fd_holders` of a slot whose json
  names another job lists only processes whose `HEAVY_JOB_ID` matches that json's `job_id` or that carry no mark, so
  `status` never shows the demoted job on a slot it gave back.
- `hold` cannot be demoted (no wrapper). A full-pool `hold` keeps every slot as today
  (`test_hold_weight_two_keeps_both_slots`) and `status` marks it `no-demote`.
- **INFERENCE:** after demotion the job keeps its real memory; the next job's admission (threshold, settle, pressure)
  reads the real MemAvailable and PSI, so memory protection is what it is for any two concurrent jobs.
- **Effect on the supervision:** after demotion `SLOTHELD` reports `all=no`, so no `slot-decision` is owed for it; the
  opt-in yield of resumable jobs is unchanged and independent.

Rejected: stopping the monopolising job at the cap (breaks «nothing is stopped», loses hours of work, and the measured
job relaunches anyway), and clamping full-pool weights to n−1 at admission (it would lose the job's exclusive start,
when model loading peaks, even when nobody waits).

## D5 — R4: a re-request keeps its turn

- **Same job:** the key `sha256(json([repo_key(cwd), pool, weight, argv]))[:16]`, where `weight` is the effective one
  (after the `ml` default and the clamp) and `argv` is the command after `--`, so options such as `--label`,
  `--max-wait` or `--detach` never change it. The label is not part of it (the
  measured relaunches changed only their labels); the repository, not the `project` basename, identifies the project;
  two worktrees of one repository running the same argv share the key, which is the same project.
- **Tombstone:** `<pool dir>/tombstones/<key>.json` = `{key, original_ts, cancelled_ts, restores, reason}`. Written
  (merging with an existing one: oldest `original_ts`, highest `restores`) when a waiter leaves the queue unadmitted by
  SIGTERM/SIGINT/SIGHUP (this includes `heavy-job stop` of a queued detached job) or `--max-wait` expiry, and by the
  queue reader that deletes a dead ticket whose json has `cwd`, `argv`, `pool` and `weight` (a SIGKILLed waiter;
  `cancelled_ts` = when it was found). Never written for a cloud stop (76), a need-memory timeout (D1), `--no-wait`
  (no ticket) or a job that was admitted.
- **Consumed** at enqueue, before the ticket is written: a tombstone of the key with `now − cancelled_ts ≤
  keep_turn_window_min` (60) and `restores < keep_turn_max_restores` (3) is taken by renaming it to a unique name (the
  first rename wins; a loser enqueues normally), then deleted. The new ticket's stamp is `original_ts`, but never older
  than the newest live ticket of the pool that is a developer-priority ticket **or already reserved** (D3) + 1 ns; its
  json carries `kept_turn: {original_ts, restores}` so a later cancel keeps the same origin. An expired tombstone is
  deleted and recorded as `turn-lost`.
- **Why the reserved clamp:** without it, a restored ticket could land ahead of a ticket that is already reserved, and
  any number of keys, each up to `keep_turn_max_restores` times, could keep doing so, which would break the bound of D3.
  With the clamp a restored job still goes ahead of every non-reserved waiter that arrived after it, which is the turn
  it lost.
- Paused ordering is applied after stamps (`waiters_ahead`), so a paused project's restored job still waits behind the
  active ones. Waiters of older code see the restored ticket in front by its name, as with `move_to_front`.

Rejected: crediting only the time already spent queued (stamp = re-request − previous wait). Fairer on paper, but it
is not what was asked («gets back its original arrival order»), and the window plus the restore cap already bound it.

## D6 — R5: the ledger and `heavy-job report`

**Ledger.** `~/.local/state/heavy-job/history.jsonl` (`$HEAVY_JOB_HISTORY`), 0600, one JSON object per line, appended
under an flock of `<path>.lock`; past `history_max_lines` (20000) it becomes `.1` (the reader reads both). Module
`global/scripts/lib/heavy_job_history.py`. Writing never fails a job (at most one stderr line per process).

| event | written by | fields besides `t` and `job` |
|-------|------------|------------------------------|
| `queued` | `acquire` | `key`, `pool`, `kind`, `weight`, `short`, `need`, `mode` (run, hold, detached), `project`, `arrival` (the ticket stamp), `kept_turn` |
| `admitted` | `claim_slots` caller | `slots` |
| `demoted` | `wait_for_exit` | `from`, `to` |
| `overstay` | `wait_for_exit` | — |
| `cancelled` | signal handler, `--max-wait`, need timeout, queue reader | `reason` (`signal`, `max-wait`, `need-timeout`, `dead-ticket`, `cloud`) |
| `ended` | `cmd_run` end; for `hold`, its guard when it watches the command | `code`, `signal` |
| `kept-turn`, `turn-lost` | enqueue | `key`, `gap_s` |

The job id is created before `acquire` (3970, 4088) and goes into the ticket json, so every event of a job carries it;
a detached job's id is its detached id.

**OOM.** The report reads the user journal once per call (`journalctl --user --since @<start> -o short-unix
--no-pager -g 'systemd-oomd killed'`, limit `report_journal_timeout_s`, 20; `$HEAVY_JOB_JOURNAL_FILE` replaces it in
tests) and maps `heavy-job-<id>.service` and `heavy-job-run-<job id>.scope` to jobs. A job admitted with no `ended`
(or ended by signal 9) and a matching line is `oom`; without a line and no longer running, `died`. An unreadable
journal makes the OOM count `unknown`, said in the output.

**Bootstrap.** The report also reads the detached directories (D-facts above) and merges them by job id (the ledger
wins), so the window before the ledger existed is covered while those directories last.

**`heavy-job report`** — read-only (writes nothing, prunes nothing):

```
heavy-job report [--hours H | --since ISO] [--mode all|attached|detached] [--json]
                 [--baseline-wait-min M] [--trace] [--simulate]
```

- Default window 72 h, mode `all`. `--mode detached` compares like with like with the audit, which counted only
  detached jobs.
- Per pool, per kind and per project: jobs done, wait (admitted − this request's `queued`) and run (ended − admitted)
  as median, p75 and p90; slot-hours (weight × time, split at a demotion) and share of the pool's slot-hours; the jobs
  with the largest shares (label, kind, project, share %).
- Cancelled while queued (count and queue hours lost, by reason), turns kept and lost (with the median gap), overstays,
  demotions, OOM kills (or `unknown`).
- The acceptance line: the median wait of non-ML jobs (kind ≠ `ml`, cpu and short pools) and, with
  `--baseline-wait-min`, its ratio to the baseline and whether it is at most 50 %. The baseline is a measurement of one
  machine, so it is an argument, never a config default.
- `--trace` prints the window as anonymised JSON lines (`pool`, `kind`, `weight`, `short`, `need`, arrival and run in
  seconds from the window start, outcome, project as `p1…pN`).
- `--simulate` replays that trace through `heavy_job_policy.simulate` under `old` (strict head-of-line, no short lane,
  no demotion) and `new` (the configured keys) and prints both non-ML medians and their ratio. Memory and pressure are
  not simulated, and a record without the `short` flag counts as short when it ran under 0.6 × `short_max_s`; the
  output says both.

## D7 — Acceptance against «the same workload»

Live waits depend on what the projects send, so «same workload» is only testable offline. The policy module exposes
`simulate(trace, policy, config) -> per-job waits` in simulated time, using the same `passable` / `may_probe` /
demotion / short-lane decisions as the live code. `test_heavy_job_policy.py` builds a deterministic workload of the
audit's shape (two cpu slots and one short slot; 61 h; a weight-2 job class that under the old policy holds both slots
about 44 % of the time; about 136 weight-1 jobs with run median about 7.5 min and p90 about 28 min; 40 of them under
3 min and declared short) and asserts:

1. under `old`, the non-ML median wait is at least 15 min (the workload reproduces a real queue);
2. under `new`, it is at most 0.5 × the `old` value;
3. under `new`, no weight-2 job waits more than `reserve_after_min` plus the longest run in the trace.

Implemented in `test_heavy_job_policy.py` (`build_workload`, seed fixed): the weight-2 class is 27 relaunches of about an
hour (the measured job was killed and relaunched again and again), 20 bursts of arrivals over the 61 h, and the 96
longer weight-1 jobs have a log-normal run. The burst parameters were chosen by looking at the `old` policy only, until
its non-ML median wait matched the audit's 27.2 min (the new policy was not consulted); the resulting figures are
old 27.2 min, new 0.0 min with the defaults, and 11.5 min (ratio 0.42) with the short lane off. No default of D8 was
tuned. The simulator does not model memory, pressure or the real contention of a demoted job, so `new` is optimistic by
construction; the fidelity check on the machine (below) is what tells how much.

If (2) fails with the defaults, the implementer tunes the defaults inside their stated meaning and says so; the
threshold 0.5 is never relaxed. On the machine, once the ledger or the detached directories cover a window,
`heavy-job report --mode detached --simulate` is run once and its `old` median is compared with the measured median of
the same window (fidelity of the simulator, recorded as evidence, not a gate).

**UNKNOWN:** how many real short jobs callers will declare with `--short` (the rule text asks for it; the report
counts them) and whether the real gap between cancel and re-request falls inside 60 min (the report counts kept and
lost turns).

**Fidelity check on the machine (2026-12-12).** `heavy-job report --mode detached --hours 72 --simulate` over the 72 h
ending 2026-12-12 06:13 (+01:00): 297 detached jobs, 187 of them finished in the build-and-test group. Almost the whole
window precedes the install (06:12), so it measures the old policy. Measured: median wait of the group 18.91 min
(n=203); median wait of the non-ML jobs 22.71 min (n=167), a ratio of 0.835 against the 27.2 min baseline. Simulator,
live configuration at the time of the run (1 slot since 2026-12-12 03:25): old 69.48 min, new 48.27 min, ratio 0.695.
Simulator with 2 slots (`HEAVY_JOB_SLOTS=2`, what the machine had during the whole window except its last 3 h): old
9.7 min, new 0.0 min. Neither simulated old median falls within ±30 % of the measured one: with 2 slots the simulator
is 57 % below 22.71 min, with 1 slot it is 3.06 times above it. Reading (inference): the real window ran with 2 slots
plus memory and pressure waits that the simulator does not model, which is why the measured value lies between the two.
This is evidence, not a gate; acceptance stays task 15.1 after 48 h.

## D8 — Configuration (`heavy-job` piece)

| key | default | meaning (0 turns it off unless said) |
|-----|---------|--------------------------------------|
| `short_slots` | 1 | slots of the short lane (`$HEAVY_JOB_SHORT_SLOTS` overrides) |
| `short_max_s` | 300 | run limit of a short job |
| `short_ban_h` | 24 | how long an overstaying key loses `--short` |
| `pass_after_min` | 10 | wait after which a cpu waiter may pass an earlier one that cannot start or a full-pool one |
| `reserve_after_min` | 45 | wait after which a cpu waiter is never passed; must exceed `pass_after_min` |
| `full_pool_hold_max_min` | 30 | hold of a whole pool after which a `run` job is demoted while somebody waits |
| `need_memory_max_wait_min` | 30 | bound of a reserved head waiting only on its declared need (0 = no limit) |
| `keep_turn_window_min` | 60 | how long a tombstone gives the turn back |
| `keep_turn_max_restores` | 3 | restores per original arrival |
| `history_max_lines` | 20000 | ledger rotation |
| `report_journal_timeout_s` | 20 | limit of the journal read of `report` |

A wrong type, a negative value or `reserve_after_min ≤ pass_after_min` falls back to the default with one stderr line
(as `watch_setting` does, 310). Fractions are accepted, so tests can set seconds.

## D9 — Existing promises this change touches

| promise (where) | after this change |
|-----------------|-------------------|
| First come, first served; a waiter is never overtaken (docstring 124–141; `QueueTest`) | kept, except the bounded pass-by of D3 and a kept turn (D5); unchanged in the light pool |
| Fairness never changes arrival order nor a job's weight (`machine-queue-fairness`) | MODIFIED delta: the same three bounded exceptions; memory admission unchanged |
| Two groups with their own queues (rule; `LightPoolTest`) | kept; a third lane is added |
| Memory and PSI admission (`AdmissionTest`, `PressureRuleTest`) | kept; extended to the short lane and `--need-memory`; cpu admission also counts short holders |
| `heavy-job memory --wait` waits (`WaitTest`) | kept outside jobs; inside a live job it answers once (D1) |
| Priority only by the developer's words (`move_to_front`) | kept; reserved, never passed, never overtaken by a kept turn; gets its first test |
| Paused projects behind active ones (`PausedProjectPriorityTest`) | kept, applied after kept turns |
| Exit codes 75, 76, 77, 79 (`SlotTest`, cloud and app-build tests) | kept; new 80; a 76 leaves no tombstone |
| `nice`, I/O priority, cgroup limits (`NicenessTest`, `CgroupLimitsTest`) | kept, also for the short lane |
| Orphan sweep (`SweepTest`) | kept; the short deadline uses the same `reap_job` |
| `--detach` survives the session (`DetachTest`) | kept; new flags travel in `job.json` |
| Nested runs (`NestedRunTest`) | kept; a short job is a nesting parent for cpu runs |
| `hold` keeps every slot it took (`WeightTest`) | kept; `hold` is never demoted |
| `SLOTHELD` / `slot-decision` (`machine-queue-fairness`) | unchanged code; a demoted job reports `all=no` |

## D10 — Behaviour registry

New contract file `scripts/toolkit/behaviors/heavy-jobs.yaml` (`contract: heavy-jobs`; `paths`: `global/scripts/heavy-job`,
`global/scripts/lib/heavy_job_*.py`, `global/hooks/heavy-job-gate`, `global/config/heavy-job.json`,
`global/rules/trabajos-pesados.md`, `global/modules/heavy-jobs.yaml`). It is written in a task, after the tests it names
exist (an entry naming a missing test fails `behavior_check check`). Entries:

Existing promises, existing tests (paths under `scripts/toolkit/tests/pieces/`):

- `HJ-FIFO`: `test_heavy_job.py::QueueTest::test_waiters_start_in_arrival_order`,
  `::QueueTest::test_weight_two_waiter_is_not_overtaken_by_a_later_weight_one`.
- `HJ-OWN-QUEUES`: `test_heavy_job.py::LightPoolTest::test_light_job_runs_while_cpu_pool_is_full_and_queued`,
  `::LightPoolTest::test_light_queue_is_its_own_fifo`.
- `HJ-MEMORY-ADMISSION`: `test_heavy_job.py::AdmissionTest::test_low_memory_blocks_while_another_job_runs`,
  `::AdmissionTest::test_low_memory_does_not_block_when_nothing_heavy_runs`.
- `HJ-PRESSURE-ADMISSION`: `test_heavy_job_pressure.py::PressureRuleTest::test_high_user_pressure_holds_a_test_job_even_with_nothing_else_running`.
- `HJ-PAUSED-BEHIND`: `test_heavy_job.py::PausedProjectPriorityTest::test_an_active_job_goes_before_earlier_paused_jobs`.
- `HJ-NO-WAIT-75`: `test_heavy_job.py::SlotTest::test_no_wait_exits_75_when_busy`.
- `HJ-APP-BUILD-77`: `test_heavy_job.py::AppBuildGuardTest::test_run_refuses_an_app_build_with_exit_77`.
- `HJ-CLOUD-76`: `test_cloud_tests.py::TestLocalGuard::test_heavy_job_refuses_it_with_76`.
- `HJ-AFFECTED-79`: `test_cloud_tests_affected.py::TestLocalGate::test_heavy_job_refuses_it_with_79_and_does_not_run_it`.
- `HJ-NICE-CGROUP`: `test_heavy_job_priority.py::NicenessTest::test_default_lowers_cpu_priority_by_ten`,
  `::CgroupLimitsTest::test_defaults_are_a_low_cpu_and_io_weight_and_a_memory_high`.
- `HJ-NO-DESCENDANT`: `test_heavy_job_orphans.py::SweepTest::test_background_child_is_stopped_when_the_job_ends`.
- `HJ-DETACH-SURVIVES`: `test_heavy_job.py::DetachTest::test_survives_the_death_of_the_launching_session`.
- `HJ-HOLD-KEEPS-SLOTS`: `test_heavy_job.py::WeightTest::test_hold_weight_two_keeps_both_slots`.

New tests (written first by the tasks; ids fixed in `tasks.md`):

- `HJ-PRIORITY-BY-ORDER` (existing promise, first test), `HJ-NEED-MEMORY-OUTSIDE-SLOT`, `HJ-MEMORY-WAIT-IN-SLOT`,
  `HJ-SHORT-LANE`, `HJ-SHORT-OVERSTAY`, `HJ-PASS-BY-BOUNDED`, `HJ-RESERVED-NOT-PASSED`, `HJ-FULL-POOL-DEMOTED`,
  `HJ-KEEP-TURN`, `HJ-LEDGER`, `HJ-REPORT`, `HJ-SIMULATED-TARGET`.

## Risks

- **Monopoly moves to the short lane:** bounded by `short_max_s`, one slot per repository, and the ban.
- **More concurrency on an overloaded machine** (short lane, demotion): every start still passes memory and pressure
  admission; the report's OOM count shows whether kills rise. INFERENCE that they will not, not proven.
- **The audit window is being pruned:** its detached directories go after 7 days, from 2026-12-16; if the change is not
  installed by then, the simulator's fidelity check uses a later window.
- **Mixed versions during install:** old waiters keep strict head-of-line and order by ticket names, which the restored
  and priority stamps already respect.

## D11 — Decisions taken during the implementation

- **The reason a waiter shows in `status` (tasks 6 and 7).** Two requirements name a reason for the same entry:
  «status SHALL give the reason `need-memory`» (R1) and «status shows the reason `passable`, or `reserved` with the
  time» (task 7.2). A waiter rewrites its own ticket in place with the rule that keeps it out (`reason`: `queue`,
  `slots`, `memory`, `pressure`, `need-memory`, or `passable` when a full-pool head lets a backlog go first) and a
  `passable` flag (it cannot start and a ticket behind it has waited `pass_after_min`). `status` adds `reserved` and
  `reserved_at` from the stamp and the settings. The entry's `reason` is the declared need when that is what fails;
  otherwise `reserved` for a reserved ticket and `passable` for a passable one; otherwise the waiter's own rule. Both
  requirements hold: a job waiting for its need always says `need-memory`, and the `reserved`/`passable` flags are in
  the entry anyway. The ticket is rewritten through the fd that holds its lock (a rename would drop the lock and make
  it look dead); a reader that catches it half-written reads it again.
- **`--no-wait` and the ledger (task 5).** A `--no-wait` job has no ticket; its `queued` is written just before its
  `admitted`, so a refused `--no-wait` leaves nothing in the ledger (it never queued).
- **Dead tickets are taken by rename (task 5).** A reader that finds a dead ticket renames it to a name of its own
  before reading and deleting it, so two readers never record the same `cancelled dead-ticket`.
- **Demotion keeps the command's duplicates of the lock files (task 8).** The flock lives on the open file description
  the wrapper shares with the command (`pass_fds`), so `LOCK_UN` in the wrapper frees the slot even though the command
  keeps its copy of the descriptor open. `fd_holders` therefore drops a process marked with another job's
  `HEAVY_JOB_ID`, or `status` would list the demoted job on the slot it gave back.
- **The short lane's own reasons (task 9).** A short waiter held back by the per-repository cap shows the reason `repo`;
  one held back by a reserved cpu head waiting for memory shows `reserved`, the reason the spec names. The hold looks
  at every reserved cpu ticket whose last reason is `memory` or `need-memory` (in practice the head).
- **Nested runs across the cpu pool and the short lane (task 9).** The spec requires a cpu or short run inside a short
  job to run inside it. The reverse case (a `--short` run inside a cpu job) is treated the same way: it is the same
  kind of work and queueing for a short slot from inside a cpu slot would count the job twice.
- **Overstay sweep (task 9).** At `short_max_s` the wrapper runs the same sweep as at a job's end (`reap_job`: SIGTERM,
  `reap_grace_s`, SIGKILL over the job's marked processes, its unit or scope), then waits for the command, records
  `overstay` and the ban, and exits 80 with `ended` code 80 in the ledger.
- **Tombstone fields (task 10).** Besides `{key, original_ts, cancelled_ts, restores, reason}` (seconds), the tombstone
  and `kept_turn` carry `original_ns`, the exact ticket stamp, so a restored ticket sorts exactly where the original
  did. `keep_turn_window_min` 0 turns the kept turn off (no tombstone written or taken). A tombstone whose `restores`
  reached `keep_turn_max_restores` is deleted and recorded as `turn-lost` with `why: restores` (an expired one with
  `why: window`). SIGHUP is now handled while queued like SIGTERM and SIGINT (exit 129, `cancelled signal`, tombstone),
  as D5 lists it; before, a SIGHUP killed the waiter without a record.
- **`heavy-job report` (task 11).** A job is in the window when any of its stamps (queued, admitted, ended, cancelled) is
  inside it. Without `--hours` or `--since` the window is 72 h. The report never creates the state or detached
  directories (it reads the slot locks of `HEAVY_JOB_DIR` only if they exist, to tell a running job from one that
  died). `--trace` prints one JSON line per record and, with `--simulate`, one more with the simulation; the text
  output and the `--json` object carry the simulation as `simulation`. The simulation replays only records that ended
  (a run time is needed), with every non-light record in the cpu pool and the machine's cpu slot count.
