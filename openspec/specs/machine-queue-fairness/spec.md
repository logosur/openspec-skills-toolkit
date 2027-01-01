# machine-queue-fairness Specification

## Purpose

Defines how the supervision reacts to a stalled machine queue and to a project that keeps every slot of a pool, and how
the liveness of a heavy job is read, without changing the arrival order of the queue or its memory admission.
Detectors: `heavy-job status` vitals and `machine_queue`. Signals: `QUEUESTALL` and the extended `SLOTHELD`. Gates: the
lock owner's Stop hook (`queue_block`, `slot_block`). Opt-in mechanism: the checkpoint yield of `heavy-job`.

## Requirements

### Requirement: A job's vitals come from its whole process tree and its output
`heavy-job status --json` SHALL report, for every running job, `vitals` with `tree_cpu_pct` (CPU of the job's whole
process tree since the previous stored sample, or over 1 s when none is younger than 10 min), `tree_rss_kib`,
`output_age_s` (age of a detached job's log, else `null`) and a `verdict` (`progressing`, `stalled` or `unknown`) as in
design D15. The text output SHALL print them on one line per job.

#### Scenario: Idle parent, busy child
- **GIVEN** a synthetic `/proc` where a job's parent used 0 % CPU and its only child 200 % between two samples
- **WHEN** `heavy-job status --json` runs
- **THEN** the job's `tree_cpu_pct` is about 200 and its `verdict` is `progressing`

#### Scenario: Nothing moves
- **GIVEN** a detached job running for 30 min whose tree used 0 % CPU and whose log is 20 min old, with the defaults
- **WHEN** `heavy-job status --json` runs
- **THEN** its `verdict` is `stalled`

#### Scenario: Unreadable tree
- **GIVEN** the job's pid is not readable in the `/proc` given
- **WHEN** `heavy-job status --json` runs
- **THEN** its `verdict` is `unknown`

### Requirement: Liveness checks of the supervision read the vitals
Every holder description that `machine_queue` builds for `QUEUED`, `QUEUESTALL` and `SLOTHELD` SHALL include the
holder's `verdict`, `tree_cpu_pct`, `tree_rss_kib` and `output_age_s` from the vitals, and SHALL NOT state that a job is
idle or alive from its parent process alone. The skill's status-report example SHALL prove liveness with these values.

#### Scenario: SLOTHELD carries the tree figures
- **GIVEN** a holder whose vitals say `progressing`, 200 % CPU and 3.8 GiB RSS
- **WHEN** `SLOTHELD` is emitted for it
- **THEN** the line contains `vitals=progressing`, `cpu=200%` and `rss=3.8GiB`

#### Scenario: The skill example
- **WHEN** `reference/vigilancia.md` is read
- **THEN** its status-report example cites `heavy-job status` vitals and does not cite `ps -p` as proof of progress

### Requirement: Streaks are counted per repository
The time a project holds slots SHALL be counted per repository, identified by the git common directory of each job's
working directory (the working directory itself when it is not in a repository), not by the `project` field, which names
a folder. Consecutive jobs of one repository separated by at most `streak_gap_s` SHALL form one streak.

#### Scenario: Two worktrees, one repository
- **GIVEN** a job from worktree A held both slots from 01:35 to 11:53 and a job from worktree B of the same repository
  took both slots at 11:53:48
- **WHEN** the streak is computed at 14:00
- **THEN** it is 12 h 25 min and names one repository

#### Scenario: A gap breaks it
- **GIVEN** the same jobs separated by 10 min during which another project held a slot
- **WHEN** the streak is computed
- **THEN** it starts at the second job

### Requirement: A stalled queue needs a recorded way out
For a job of the project queued for `queued_exit_after_min`, the watcher SHALL emit
`QUEUESTALL <pid> <waited> pos=<n> ahead=<n> holder=«<label>» of <project> streak=<s> vitals=<verdict>` once per
`(job, renewal)`, adding `holder paused` or `holder unsupervised` when that applies. `supervisor-lock queue-exit` SHALL
record a way out (`cloud`, `other-work` or `park`; checks of design D11) valid for `queued_exit_renew_min`; once it
expires, `QUEUESTALL` SHALL return.

#### Scenario: A reason too short
- **WHEN** `queue-exit --exit park --reason "later"` runs
- **THEN** it exits 2 and records nothing

#### Scenario: One hour in the queue
- **GIVEN** a job of the project queued 61 min ago, `queued_exit_after_min` 60, no record
- **WHEN** the watcher polls the queue
- **THEN** it prints one `QUEUESTALL` line for that job

#### Scenario: Cloud way out without a run
- **WHEN** `queue-exit --exit cloud --reason "the suite has a cloud recipe"` runs without `--run`
- **THEN** it exits 2 and records nothing

#### Scenario: Cloud run of another project
- **GIVEN** a cloud run id that only the ledger of another project holds
- **WHEN** `queue-exit --exit cloud --run <that id>` (or `slot-decision --decision cloud`) runs
- **THEN** it exits 2 and records nothing: the run must be in the ledger of this project's repository

#### Scenario: Park, then expiry
- **GIVEN** a `park` record written 121 min ago with `queued_exit_renew_min` 120 and the job still queued
- **WHEN** the watcher polls the queue
- **THEN** it prints `QUEUESTALL` again

#### Scenario: Holder without a supervisor
- **GIVEN** the slots are held by a repository with no live lock
- **WHEN** `QUEUESTALL` is emitted
- **THEN** the line contains `holder unsupervised`

### Requirement: A supervisor cannot end its turn over a stalled queue without a way out
The lock owner's Stop hook SHALL block the turn end while a `QUEUESTALL` job of its project has no valid `queue-exit`
record, giving the three `queue-exit` forms. It SHALL block at most 2 times per `(job, renewal)`, SHALL not apply in a
paused project or during a fallback episode, and SHALL fail open.

#### Scenario: Missing record
- **GIVEN** a `QUEUESTALL` job without a record
- **WHEN** the owner's turn ends with its watcher armed
- **THEN** the hook blocks and the reason contains `supervisor-lock queue-exit`

#### Scenario: Recorded
- **GIVEN** a valid `other-work` record for that job
- **WHEN** the owner's turn ends
- **THEN** this check does not block

### Requirement: The holder of every slot answers for it
`SLOTHELD` SHALL carry `streak=<s> all=<yes|no> waiting=<n> oldest=<s>` and the vitals. When `all=yes`, `waiting>0` and
the streak reaches `slot_streak_decision_min`, or the holder is `stalled`, the holder's lock owner SHALL record a
`supervisor-lock slot-decision` (checks of design D12) valid for `slot_decision_renew_min`; its Stop hook SHALL block,
at most 2 times per `(job, renewal)`, while there is none. A paused holder owes none.

#### Scenario: Decision forms are checked
- **WHEN** `slot-decision` runs with `cloud` and no `--run`, or with `stop-own` for a job of another repository
- **THEN** it exits 2 and records nothing

#### Scenario: Twelve hours holding both slots
- **GIVEN** a repository's streak of 12 h holding both slots of the pool, 9 jobs waiting, `slot_streak_decision_min` 120
- **WHEN** the holder's watcher polls the queue
- **THEN** `SLOTHELD` contains `streak=12h`, `all=yes`, `waiting=9` and the owner's Stop hook blocks until a
  `slot-decision` is recorded

#### Scenario: Holding one slot of two
- **GIVEN** a job holding one slot of two for 3 h while others wait
- **WHEN** `SLOTHELD` is emitted
- **THEN** it contains `all=no` and no decision is required unless its verdict is `stalled`

#### Scenario: Stalled holder
- **GIVEN** a holder whose vitals say `stalled`
- **WHEN** `SLOTHELD` is emitted
- **THEN** a decision is required whatever the streak

#### Scenario: Stalled holder with nobody in the queue
- **GIVEN** a holder whose vitals say `stalled` and an empty queue in its pool
- **WHEN** the project's watcher polls the queue
- **THEN** `SLOTHELD` is emitted with `waiting=0` and no decision is owed: the Stop hook does not block and nothing is
  stopped or reordered. A holder with any other verdict and nobody waiting emits nothing.

#### Scenario: Yield refused for a non-resumable job
- **WHEN** `slot-decision --decision yield` names a job launched without `--resumable`
- **THEN** it exits 2 and records nothing

### Requirement: Fairness bends arrival order only within stated bounds and never memory admission
No mechanism SHALL move a waiting ticket ahead of an older one, change a job's weight, or admit a job the memory, settle
and pressure rules would not admit, except the bounded pass-by, kept turn and demotion of `heavy-job-queue-fairness`.
A yielded job SHALL take a new ticket at the tail of its pool's queue and SHALL be admitted only by the normal rules.
Priority SHALL remain only the developer's order (`heavy-job priority`, `--priority-order`), never passed.

#### Scenario: The yielded job goes to the tail
- **GIVEN** jobs W1 (queued 09:20) and W2 (queued 10:00) waiting, and a resumable holder that yields at 14:00
- **WHEN** the queue is read after the yield
- **THEN** the order is W1, W2, then the yielded job

#### Scenario: Admission still applies to the head
- **GIVEN** the yielded job is at the head and available memory is below its weight times the threshold while another
  job runs
- **WHEN** it probes the slots
- **THEN** it is not admitted and keeps waiting

#### Scenario: A passing job still needs its own admission
- **GIVEN** a weight-1 ticket that waited 30 min behind a weight-2 head that cannot start, one free slot, another job
  running and MemAvailable below the weight-1 threshold
- **WHEN** the weight-1 ticket polls
- **THEN** it is not admitted and keeps waiting with reason `memory`

#### Scenario: Within the defaults arrival order holds
- **GIVEN** the default configuration and waiters that have all waited less than `pass_after_min`
- **WHEN** they start
- **THEN** they start in arrival order, as before this change

### Requirement: Resumable detached jobs are asked to yield only when the owner turns it on
`heavy-job run --detach --resumable` SHALL give the job `HEAVY_JOB_YIELD_FILE`; `--resumable` without `--detach` SHALL
exit 2. With `yield.enabled` true, when the job's repository has held every slot of its pool for `yield.streak_max_min`
and another job waits, `heavy-job` SHALL write that file once. With `yield.enabled` false (the default), or without
`--resumable`, no file SHALL be written and nothing SHALL be stopped.

#### Scenario: Off by default
- **GIVEN** the default configuration and a resumable job past the streak cap with others waiting
- **WHEN** `heavy-job` checks it
- **THEN** no yield file is written

#### Scenario: Attached resumable
- **WHEN** `heavy-job run --resumable -- make long` runs without `--detach`
- **THEN** it exits 2

### Requirement: A yielded job re-queues at the tail and a late one is never forced
A job that exits with 78 after a yield request SHALL be treated as yielded: its runner releases the slots, records
`yielded` with the time in the job's directory and takes a new ticket, keeping the job id so `heavy-job wait <id>`
follows it. A job still running `yield.grace_min` after the request SHALL be left running and `SLOTHELD` SHALL say
`yield-late`.

#### Scenario: Yield and re-queue
- **GIVEN** `yield.enabled` true, a resumable job past `yield.streak_max_min` with others waiting
- **WHEN** the job sees the file and exits 78
- **THEN** its slots are free, its directory records `yielded` and it has a new ticket at the tail with the same id

#### Scenario: Late yield is not forced
- **GIVEN** the yield was requested 25 min ago with `yield.grace_min` 20 and the job still runs
- **WHEN** `heavy-job status` runs
- **THEN** the job is still running and the holder's `SLOTHELD` contains `yield-late`

### Requirement: Queue and slot settings are configuration with stated defaults
The supervision piece SHALL hold `queued_exit_after_min` (60), `queued_exit_renew_min` (120), `slot_streak_decision_min`
(120), `slot_decision_renew_min` (120) and `streak_gap_s` (120); the heavy-job piece SHALL hold `vitals_min_cpu_pct` (5),
`vitals_output_stale_s` (600) and `yield` (`{"enabled": false, "streak_max_min": 180, "grace_min": 20}`). A value of the
wrong type or out of range SHALL fall back to its default with one stderr line.

#### Scenario: Wrong yield value
- **GIVEN** `yield.streak_max_min` is `-5`
- **WHEN** `heavy-job status` runs
- **THEN** it uses 180 and stderr says so
