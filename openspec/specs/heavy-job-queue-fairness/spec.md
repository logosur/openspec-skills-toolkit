# heavy-job-queue-fairness Specification

## Purpose

TBD - created by archiving change heavy-job-queue-fairness. Update Purpose after archive.

## Requirements

### Requirement: A declared memory need is waited for outside the slots
`heavy-job run|hold [--detach] --need-memory PCT` SHALL apply the verdict of `heavy-job memory --need PCT` as an
admission rule of the job, after its slots are probed and before they are claimed. While the verdict is WAIT or UNKNOWN
the job SHALL hold no slot, SHALL keep its ticket and `status` SHALL give the reason `need-memory`. The rule SHALL apply
even when no other heavy job runs.

#### Scenario: The job waits in the queue, not in the slots
- **GIVEN** two free cpu slots, MemAvailable at 20 % of MemTotal, low pressure and the default reserve of 15 %
- **WHEN** a session runs `heavy-job run --need-memory 20 -- CMD`
- **THEN** CMD has not started, `status --json` shows both slots free and the job in the queue with reason
  `need-memory`, and once MemAvailable reaches 35 % CMD starts

#### Scenario: Nothing else running does not waive the declared need
- **GIVEN** no other heavy job and MemAvailable below need plus reserve
- **WHEN** the job is at the head
- **THEN** it is not admitted

#### Scenario: Detached
- **WHEN** `heavy-job run --detach --need-memory 20 -- CMD` is launched
- **THEN** its `job.json` holds `need_memory: 20` and its runner applies the rule

### Requirement: A reserved head waits for its declared need only for a bounded time
A head that is reserved, has a free slot and whose declared need is not met SHALL exit 75 after
`need_memory_max_wait_min` of that state (0 = no limit), saying so with the memory audit hint, and SHALL leave no
tombstone. Another admission rule failing on the same poll (memory pressure, settle, I/O pressure, disk) SHALL NOT
restart that time; it SHALL restart only when the need is met or the job is not a reserved head with a free slot.

#### Scenario: Bounded need wait
- **GIVEN** `pass_after_min` 0.005, `reserve_after_min` 0.01, `need_memory_max_wait_min` 0.02 and a need that is never
  met
- **WHEN** the job is the head of the cpu queue
- **THEN** it exits 75 within a few seconds after becoming reserved, the next waiter becomes the head, and no tombstone
  of its key exists

#### Scenario: Another rule in between does not restart the wait
- **GIVEN** a reserved head with a free slot, a need that is never met and a memory pressure that goes above and below
  the admission limit every few polls, so the reported reason alternates between `pressure` and `need-memory`
- **WHEN** `need_memory_max_wait_min` has passed
- **THEN** it exits 75

### Requirement: Inside a live job, a memory wait answers once
`heavy-job memory --wait` run by a process with a live job mark (`HEAVY_JOB_ID` and a live `HEAVY_JOB_OWNER`) SHALL NOT
wait: it SHALL print the verdict once, exit 0 on GO and 75 on WAIT at once, and say on stderr that `run --need-memory`
waits outside the slot. Outside a live job, `memory` SHALL behave as before.

#### Scenario: WAIT inside a slot
- **GIVEN** a process with a live job mark and memory short of the need
- **WHEN** it runs `heavy-job memory --need 20 --wait --max-wait 900`
- **THEN** it exits 75 in under 2 s and stderr names `--need-memory`

#### Scenario: Outside a job nothing changes
- **GIVEN** no job mark and memory short of the need, then freed after 1 s
- **WHEN** a session runs `heavy-job memory --need 20 --wait --max-wait 30`
- **THEN** it waits and exits 0 once memory is freed

### Requirement: The gate denies a memory wait wrapped in a slot
The PreToolUse gate SHALL deny a line where a real `heavy-job run|hold … -- CMD` wraps a command that runs
`heavy-job memory … --wait`, with a reason that names `--need-memory`, and SHALL fail open on any error. A standalone
`heavy-job memory` and `heavy-job run --need-memory P -- CMD` SHALL pass.

#### Scenario: Wrapped wait
- **WHEN** the line is `heavy-job run --kind ml -- sh -c 'timeout 900 heavy-job memory --need 20 --wait && python serve.py'`
- **THEN** the gate denies it and the reason contains `--need-memory`

#### Scenario: The right form
- **WHEN** the line is `heavy-job run --kind ml --need-memory 20 -- python serve.py`
- **THEN** the gate allows it

### Requirement: Short jobs have a lane of their own
`heavy-job run --short` SHALL send an eligible job to the `short` pool, with its own `short_slots` slots (default 1; 0
turns the lane off) and its own FIFO queue in `<state>/short/`. A short job SHALL get `HEAVY_JOB_SLOT` and
`HEAVY_JOB_POOL=short`.

#### Scenario: A short job runs while both cpu slots are held
- **GIVEN** both cpu slots held by long jobs and three cpu waiters
- **WHEN** a session runs `heavy-job run --short -- pytest tests/unit`
- **THEN** it starts at once in the short slot and the cpu queue is unchanged

#### Scenario: Lane off
- **GIVEN** `short_slots` 0
- **WHEN** a session runs `heavy-job run --short -- CMD`
- **THEN** it waits in the cpu queue and stderr says the lane is off

### Requirement: Only short-shaped jobs may take the short lane
`--short` SHALL be accepted only for a command whose pool is cpu, with weight 1 and a kind other than `ml`, `emulator`,
`render` and `e2e`. `hold --short`, `--short` with a weight above 1 and `--short` with an excluded kind SHALL exit 2. A
light command SHALL ignore `--short` with one stderr line.

#### Scenario: Ineligible requests
- **WHEN** a session runs `heavy-job hold --short -- CMD`, `heavy-job run --short --weight 2 -- CMD` or
  `heavy-job run --short --kind ml -- CMD`
- **THEN** each exits 2

#### Scenario: A light command
- **WHEN** a session runs `heavy-job run --short -- npm ci`
- **THEN** it runs in the light pool and stderr says `--short` was ignored

### Requirement: Short jobs pass the build-and-tests admission
A short job SHALL pass the memory threshold, settle and pressure rules of the cpu pool, counting the holders of the cpu
and short pools, and the cpu pool's admission SHALL count the short holders. While a reserved cpu head is blocked by
memory (threshold or declared need), no new short job SHALL be admitted.

#### Scenario: Admission still applies
- **GIVEN** a cpu job running and MemAvailable below the cpu threshold
- **WHEN** a short job is the head of the short lane
- **THEN** it waits with reason `memory`

#### Scenario: A reserved cpu head blocked by memory holds the lane
- **GIVEN** a reserved cpu head blocked by the memory rule
- **WHEN** a short job reaches the head of the short lane with a free short slot
- **THEN** it waits with reason `reserved`

### Requirement: A run inside a short job does not queue again
A `heavy-job run` of the cpu or short pool typed inside a live short job SHALL run inside that job's slot, as a nested
run does today, and its time SHALL count towards the short job's limit.

#### Scenario: Nested run
- **WHEN** the command of a short job runs `heavy-job run -- CMD2`
- **THEN** CMD2 runs inside the short job's slot and stderr says so

### Requirement: A short job that overstays is stopped
A short job still running `short_max_s` after its admission SHALL be stopped with the job sweep (SIGTERM,
`reap_grace_s`, SIGKILL, every process of the job), SHALL exit 80 and SHALL record `overstay` in the ledger.
`heavy-job wait` SHALL return 80 for a detached one.

#### Scenario: Overstay
- **GIVEN** `short_max_s` 1
- **WHEN** a session runs `heavy-job run --short -- sh -c 'sleep 30 & sleep 30'`
- **THEN** it exits 80 within `1 + reap_grace_s` s plus a margin, no process of the job is left, and the ledger has
  `overstay` for its job id

#### Scenario: Detached wait returns 80
- **WHEN** a detached short job overstays
- **THEN** `heavy-job wait <id>` returns 80

### Requirement: An overstaying key loses the lane for a while
After an overstay, the job's key SHALL be banned from the short lane for `short_ban_h`. A later `--short` request of a
banned key SHALL run in the cpu queue with one stderr line, never fail for that reason.

#### Scenario: Banned key goes to the normal queue
- **GIVEN** the key overstayed 1 h ago and `short_ban_h` 24
- **WHEN** the same command is requested with `--short`
- **THEN** it waits in the cpu queue, stderr says why, and its exit code is the command's

### Requirement: One short slot per repository at a time
A short waiter whose repository (`repo_key`) already holds a short slot SHALL wait; a later short waiter of another
repository MAY start ahead of a waiter held back only by that cap.

#### Scenario: Two repositories, two short slots
- **GIVEN** `short_slots` 2, repository A holding one short slot, then a short waiter of A and a later one of B
- **WHEN** they poll
- **THEN** B's job starts and A's waits until A's first short job ends

### Requirement: A cpu waiter may pass an earlier one that cannot start
In the cpu pool, a ticket W SHALL probe the slots when every ticket ahead of it is passable for it. An earlier ticket A
is passable for W when `pass_after_min` > 0, W has waited at least `pass_after_min`, A is not reserved, and A cannot
start now (weight does not fit the free slots, `admission_block` fails for its weight, or its need fails) or its weight
equals the pool size. The light pool and the short lane SHALL keep their FIFO.

#### Scenario: A long-waiting job uses the slot a weight-2 head cannot use
- **GIVEN** a cpu pool of 2, slot 0 held by a long job, a weight-2 ticket F that arrived 20 min ago and a weight-1
  ticket W that arrived 12 min ago, defaults
- **WHEN** W polls the queue
- **THEN** W takes slot 1 and F keeps the head of the queue

#### Scenario: A fresh arrival does not pass
- **GIVEN** the same pool and F, and W arrived 1 min ago
- **WHEN** W polls the queue
- **THEN** W waits with reason `queue`, as in
  `QueueTest::test_weight_two_waiter_is_not_overtaken_by_a_later_weight_one`, which passes unchanged

#### Scenario: Order kept among jobs that can start
- **GIVEN** two weight-1 tickets W1 (waited 30 min) and W2 (waited 20 min) behind a weight-2 head and one free slot
- **WHEN** they poll
- **THEN** W1 starts and W2 keeps waiting

### Requirement: A full-pool job does not enter over a long-waiting backlog
A head whose weight equals the pool size and that could start SHALL NOT claim while a later ticket that can start finds
it passable; that ticket SHALL start instead.

#### Scenario: Backlog first
- **GIVEN** both slots free, F (weight 2) at the head for 20 min and W behind it for 15 min, defaults
- **WHEN** both poll
- **THEN** W starts and F does not claim

### Requirement: The wait of a passed job is bounded by its reservation
A ticket that has waited `reserve_after_min`, or carries the developer's priority, SHALL be reserved: no ticket behind
it in the cpu pool SHALL start before it, and no kept turn SHALL be stamped ahead of it. A later developer-priority
ticket and the rule that active projects go before paused ones still apply. `reserve_after_min` SHALL exceed
`pass_after_min`; otherwise both SHALL fall back to their defaults with one stderr line.

#### Scenario: Reserved head
- **GIVEN** F (weight 2) has waited 46 min with defaults, slot 0 held, slot 1 free, and W waited 30 min
- **WHEN** W polls
- **THEN** W waits, and F takes both slots when slot 0 frees and its admission passes

#### Scenario: Developer priority is never passed
- **GIVEN** a ticket moved to the front by `heavy-job priority` that cannot start, and a later ticket that waited 30 min
- **WHEN** the later ticket polls
- **THEN** it waits

#### Scenario: Wrong bounds
- **GIVEN** `pass_after_min` 50 and `reserve_after_min` 45
- **WHEN** `heavy-job status` runs
- **THEN** it uses 10 and 45 and stderr says so

### Requirement: A run that holds a whole group while others wait is demoted
A `run` job (attached or detached) whose weight equals its pool size n ≥ 2 and that has held all n slots for
`full_pool_hold_max_min` (0 = off) while its pool's queue has a live ticket SHALL release every slot but its first with
`flock(LOCK_UN)`, rewrite its slot json with weight 1, `demoted_from` and `demoted_at`, and record `demoted`, once per
job. It SHALL keep running and SHALL receive no signal.

#### Scenario: Demotion
- **GIVEN** `full_pool_hold_max_min` 0.01, a pool of 2 and `$HEAVY_JOB_DEMOTE_POLL` 0.2
- **WHEN** a weight-2 `run` holds both slots and a weight-1 job is queued
- **THEN** within a few seconds the weight-1 job runs in slot 1 while the weight-2 command still runs, slot 0's json
  says weight 1 and `demoted_from: 2`, and the weight-2 command later exits with its own code

#### Scenario: Nobody waits
- **GIVEN** the same settings and an empty queue
- **WHEN** a weight-2 `run` holds both slots past the limit
- **THEN** it keeps both slots

### Requirement: A hold is never demoted and a released slot shows its real holder
A `hold` SHALL never be demoted, and `status` SHALL mark a full-pool hold `no-demote`. `status` SHALL NOT list a
process of a demoted job as a holder of a slot that job released.

#### Scenario: Hold keeps its slots
- **GIVEN** `full_pool_hold_max_min` 0.01
- **WHEN** `heavy-job hold --weight 2 -- CMD` holds both slots with a waiter queued
- **THEN** it keeps both slots and `status` marks it `no-demote`

#### Scenario: Released slot
- **GIVEN** a demoted job whose command keeps an open descriptor of slot 1, and another job now holding slot 1
- **WHEN** `status --json` runs
- **THEN** slot 1 lists the new holder only

### Requirement: A queued job that leaves unadmitted leaves a tombstone
The key of a job SHALL be the hash of its repository (`repo_key`), pool, weight and argv. A waiter that leaves a queue
unadmitted by SIGTERM, SIGINT or SIGHUP (also `heavy-job stop`), by `--max-wait`, or as a dead ticket deleted by a queue
reader SHALL leave `{key, original_ts, cancelled_ts, restores}` in its pool. A cloud stop (76), a need-memory timeout,
`--no-wait` and an admitted job SHALL leave none.

#### Scenario: A SIGKILLed waiter
- **WHEN** a waiter is killed with SIGKILL and another waiter's queue read deletes its ticket
- **THEN** a tombstone with its key exists

#### Scenario: A cloud stop keeps nothing
- **WHEN** a queued job is stopped by cloud-tests (exit 76)
- **THEN** no tombstone is written

### Requirement: A re-request of the same job gets its turn back
A job enqueued within `keep_turn_window_min` of a tombstone of its key, with `restores` below `keep_turn_max_restores`,
SHALL take the tombstone atomically (one taker) and enqueue with its `original_ts`, never older than the newest live
priority or reserved ticket of the pool. The key SHALL use the effective weight and the argv after `--`. Paused projects
SHALL still wait behind active ones. An expired tombstone SHALL be deleted and recorded as `turn-lost`.

#### Scenario: Cancel and re-request
- **GIVEN** jobs A (queued 10:00), B (10:05) and C (10:10) waiting, and A is stopped with SIGTERM at 10:21
- **WHEN** the same command in the same repository is requested at 10:40
- **THEN** its ticket has the stamp of 10:00 and the queue order is A, B, C

#### Scenario: Another label is the same job
- **WHEN** the re-request differs from the original only in `--label`
- **THEN** it gets the original stamp

#### Scenario: Outside the window
- **GIVEN** `keep_turn_window_min` 60 and a cancel 61 min ago
- **WHEN** the same job is requested
- **THEN** it is stamped now and the ledger has `turn-lost`

#### Scenario: Two takers
- **WHEN** two requests of the same key enqueue at the same moment with one tombstone
- **THEN** exactly one gets the original stamp

#### Scenario: Priority stays first
- **GIVEN** a tombstone with `original_ts` 10:00 and a live priority ticket of the same pool stamped 10:04:59
- **WHEN** the job is re-requested
- **THEN** its stamp is 1 ns after the priority ticket's and the priority ticket stays first

#### Scenario: A restored ticket never lands ahead of a reserved one
- **GIVEN** `reserve_after_min` 45, a weight-2 ticket F queued at 10:00 and reserved since 10:45, and a tombstone with
  `original_ts` 09:50 cancelled at 10:30
- **WHEN** the same job is re-requested at 10:50
- **THEN** its stamp is 1 ns after F's and F stays ahead of it

### Requirement: Every job leaves a durable history
`heavy-job` SHALL append one JSON line per event to `~/.local/state/heavy-job/history.jsonl` (`$HEAVY_JOB_HISTORY`),
mode 0600, under an flock: `queued`, `admitted`, `demoted`, `overstay`, `cancelled` (`reason`), `ended` (`code`,
`signal`), `kept-turn` and `turn-lost`, each with `t` and the job id, for attached `run`, `hold` and detached jobs.

#### Scenario: One attached run
- **WHEN** `heavy-job run -- true` runs with nothing else
- **THEN** the ledger has `queued`, `admitted` and `ended` with code 0 for one job id

#### Scenario: Cancelled while queued
- **WHEN** a queued waiter receives SIGTERM
- **THEN** the ledger has `cancelled` with reason `signal` and no `admitted` for its job id

#### Scenario: A detached job uses its detached id
- **WHEN** `heavy-job run --detach -- true` ends
- **THEN** its ledger events carry its detached id

### Requirement: The history never harms a job and is rotated
A failure to write the ledger SHALL never change a job's outcome and SHALL print at most one stderr line per process.
Past `history_max_lines` the ledger SHALL be rotated to `.1`, and readers SHALL read both files.

#### Scenario: Unwritable ledger
- **GIVEN** `$HEAVY_JOB_HISTORY` in a read-only directory
- **WHEN** `heavy-job run -- sh -c 'exit 3'` runs
- **THEN** it exits 3 and stderr has at most one line about the ledger

#### Scenario: Rotation
- **GIVEN** `history_max_lines` 10 and a ledger of 10 lines
- **WHEN** one more event is appended
- **THEN** `.1` holds the old lines, the ledger holds the new one, and the report reads both

### Requirement: `heavy-job report` gives wait, run and slot share per group
`heavy-job report [--hours H | --since ISO] [--mode all|attached|detached] [--json]` SHALL be read-only and SHALL give,
from the ledger merged with the detached job directories (by job id, the ledger wins), per pool, per kind and per
project: jobs done, wait and run time as median, p75 and p90, and slot-hours with each job's share of its pool's
slot-hours, split at a demotion.

#### Scenario: Percentiles per group
- **GIVEN** a ledger with five finished cpu jobs that waited 1, 2, 3, 4 and 10 min
- **WHEN** `heavy-job report --json` runs
- **THEN** the cpu group's wait is p50 3 min, p75 4 min and p90 between 4 and 10 min

#### Scenario: Slot share of a monopolist
- **GIVEN** a weight-2 job that held both slots for 6 h and four weight-1 jobs of 1 h each in a 12 h window
- **WHEN** the report runs
- **THEN** the weight-2 job's share of the cpu pool's slot-hours is 75 %

#### Scenario: Read-only
- **WHEN** the report runs
- **THEN** the ledger, the detached directories and the state dir are byte-for-byte unchanged

#### Scenario: Before the ledger
- **GIVEN** only detached directories (no ledger) with `requested_ts`, `admitted` and `exit.json`
- **WHEN** `heavy-job report --mode detached` runs
- **THEN** their waits and runs are counted

### Requirement: The report counts cancels, kept turns, overstays, demotions and OOM kills
The report SHALL count jobs cancelled while queued with the queue hours lost by reason, turns kept and lost, overstays,
demotions, and jobs killed by systemd-oomd from the user journal lines `<unit>: systemd-oomd killed` of
`heavy-job-<id>.service` and `heavy-job-run-<job id>.scope` (`$HEAVY_JOB_JOURNAL_FILE` in tests), `unknown` when the
journal cannot be read.

#### Scenario: OOM from the journal
- **GIVEN** a detached job admitted with no `ended` and a journal file line
  `heavy-job-<its id>.service: systemd-oomd killed 3 process(es) in this unit.`
- **WHEN** the report runs
- **THEN** it counts one OOM kill for that job's group and kind

#### Scenario: Journal unreadable
- **GIVEN** `$HEAVY_JOB_JOURNAL_FILE` names a missing file
- **WHEN** the report runs
- **THEN** OOM kills are shown as `unknown` and the rest is printed

#### Scenario: Lost queue time
- **GIVEN** two jobs cancelled by signal after 20 and 40 min in the queue
- **WHEN** the report runs
- **THEN** it shows 2 cancelled and 1.0 h lost for reason `signal`

### Requirement: The report states the acceptance figure and can replay its window
The report SHALL print the median wait of non-ML jobs (cpu and short pools) and, with `--baseline-wait-min M`, its
ratio to M and whether it is at most 50 %. `--trace` SHALL print the window as anonymised JSON lines; `--simulate`
SHALL replay them under the old and the new policy and print both non-ML medians, saying that memory and pressure are
not simulated.

#### Scenario: Baseline ratio
- **GIVEN** finished non-ML jobs whose median wait is 12 min
- **WHEN** `heavy-job report --baseline-wait-min 27.2` runs
- **THEN** it prints a ratio of about 44 % and that the target is met

#### Scenario: Anonymised trace
- **WHEN** `heavy-job report --trace` runs
- **THEN** no line contains a path, an argv or a project name, and projects appear as `p1`, `p2`…

### Requirement: With the same workload, the non-ML median wait at least halves
`heavy_job_policy.simulate` SHALL replay a trace with the decisions of the live queue. On a deterministic workload of
the audit's shape (described in design D7), the non-ML median wait under the new policy with the default configuration
SHALL be at most half of the old policy's, the old one SHALL be at least 15 min, and no weight-2 job SHALL wait more
than `reserve_after_min` plus the longest run of the trace.

#### Scenario: Target met
- **WHEN** the policy test replays that workload under `old` and `new`
- **THEN** `new` non-ML median ≤ 0.5 × `old` non-ML median, `old` ≥ 15 min, and the weight-2 bound holds

#### Scenario: The live queue uses the policy
- **GIVEN** the policy's pass decision patched to refuse every pass
- **WHEN** the scenario «A long-waiting job uses the slot a weight-2 head cannot use» runs
- **THEN** W does not start

### Requirement: New settings have safe defaults and fall back on bad values
The `heavy-job` config piece SHALL hold `short_slots` (1), `short_max_s` (300), `short_ban_h` (24), `pass_after_min`
(10), `reserve_after_min` (45), `full_pool_hold_max_min` (30), `need_memory_max_wait_min` (30), `keep_turn_window_min`
(60), `keep_turn_max_restores` (3), `history_max_lines` (20000) and `report_journal_timeout_s` (20). A wrong type or a
negative value SHALL fall back to the default with one stderr line; fractions SHALL be accepted.

#### Scenario: Wrong value
- **GIVEN** `short_max_s` is `"five"`
- **WHEN** `heavy-job status` runs
- **THEN** it uses 300 and stderr says so once
