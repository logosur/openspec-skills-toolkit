# heavy-job-io-admission Specification

## Purpose

TBD - created by archiving change heavy-job-io-admission. Update Purpose after archive.

## Requirements

### Requirement: R1.1 — Jobs wait while the system I/O pressure is above its limit
`heavy-job run|hold [--detach]` SHALL NOT admit a job of the build-and-tests group or of the short lane while the
`full` avg60 value of `/proc/pressure/io` (`$HEAVY_JOB_IO_PRESSURE` in tests) is above `admission_io_full_max_pct`.
The block reason SHALL be `io-pressure`. The rule SHALL apply whether or not another heavy job runs. At 0 (the default)
it SHALL never block.

#### Scenario: High I/O pressure holds a test job with nothing else running
- **GIVEN** `admission_io_full_max_pct` 30, an I/O PSI file with `full avg60=45.00`, free slots and no other job
- **WHEN** a session runs `heavy-job run --max-wait 2 -- true`
- **THEN** it exits 75 and its stderr names `io-pressure`, 45 and 30

#### Scenario: The job starts once the pressure falls
- **GIVEN** the same job waiting with reason `io-pressure`
- **WHEN** the file is rewritten with `full avg60=10.00`
- **THEN** the job is admitted within two polls

#### Scenario: Off by default
- **GIVEN** no `admission_io_full_max_pct` in the config and `full avg60=99.00`
- **WHEN** `heavy-job run -- true` runs
- **THEN** it exits 0 at once

### Requirement: R1.2 — In the rest group only installs wait for I/O, and no reading never blocks
A job of the rest group SHALL wait for I/O pressure (R1.1) only when its command classifies as an install, or when an
opaque command is declared `--kind install`, whatever `--kind` says otherwise. Typecheck, lint and light commands SHALL
never wait for it. A missing or unreadable PSI file SHALL never block any job.

#### Scenario: An install of the rest group waits, a lint does not
- **GIVEN** the limit 30 and `full avg60=45.00`
- **WHEN** `heavy-job run --max-wait 2 --kind install -- <opaque script>` and `heavy-job run --kind lint -- <opaque
  script>` run, both routed to the rest group
- **THEN** the install exits 75 with `io-pressure` and the lint exits 0

#### Scenario: The command decides, not the kind
- **GIVEN** the limit 30, `full avg60=45.00` and a fake `npm` on `PATH`
- **WHEN** `heavy-job run --max-wait 2 --kind gate -- npm ci` runs
- **THEN** it goes to the rest group and exits 75 with `io-pressure`

#### Scenario: No reading, no block
- **GIVEN** the limit 30 and `$HEAVY_JOB_IO_PRESSURE` naming a missing file
- **WHEN** `heavy-job run -- true` runs
- **THEN** it exits 0 and `status` says the I/O reading is missing

### Requirement: R2 — Jobs wait while a filesystem they use is short of free space
A job of any group SHALL NOT be admitted while the filesystem of its working directory or of `$HOME` (each device
checked once) has less available space than `admission_disk_min_free_gib` GiB or less than
`admission_disk_min_free_pct` % of its size. The block reason SHALL be `disk` and its text SHALL name the path, the free
GiB and % and the minimum. Each key at 0 (the default) SHALL turn its half off. A filesystem without a reading SHALL
never block.

#### Scenario: Low free space holds a light job too
- **GIVEN** `admission_disk_min_free_pct` 10 and a fake reading of the job's directory at 6 % free
- **WHEN** `heavy-job run --max-wait 2 --kind lint -- <opaque script>` runs
- **THEN** it exits 75 and stderr names `disk`, the path, 6 % and 10 %

#### Scenario: Either half blocks
- **GIVEN** `admission_disk_min_free_gib` 5, `admission_disk_min_free_pct` 0 and `$HOME` at 3 GiB and 40 % free
- **WHEN** a test job is requested
- **THEN** it waits with reason `disk`

#### Scenario: Pass-by sees the waiter's own filesystem
- **GIVEN** a cpu head blocked by `disk` on its filesystem and a later waiter that has waited `pass_after_min`, on
  another filesystem with enough space
- **WHEN** the later waiter polls
- **THEN** it is admitted, and the head keeps reason `disk`

### Requirement: R3.1 — Waiting for I/O or disk costs no slot and stops nothing
A job waiting with reason `io-pressure` or `disk` SHALL hold no slot, and no running job SHALL be stopped, signalled or
slowed by these rules. `--max-wait` and `--no-wait` SHALL exit 75 for them. A job with the developer's priority SHALL
still be subject to both rules: the priority puts it first in its queue, it does not lift them. While a reserved cpu head
waits with reason `io-pressure` or `disk`, no short job SHALL be admitted (reason `reserved`).

#### Scenario: Waiting holds no slot
- **GIVEN** a 2-slot cpu pool and a job waiting with reason `io-pressure`
- **WHEN** `status --json` is read
- **THEN** both slots are free and the job is in the queue

#### Scenario: Priority does not lift the I/O rule
- **GIVEN** the I/O limit 30, `full avg60=45.00` and a test job waiting with the developer's priority at the head
- **WHEN** it polls
- **THEN** it keeps waiting with reason `io-pressure` and is admitted only once the pressure falls (or through the escape
  of R3.2)

#### Scenario: Short jobs do not starve a reserved head waiting for I/O
- **GIVEN** a reserved cpu head waiting with reason `io-pressure`
- **WHEN** a short job polls
- **THEN** it waits with reason `reserved`

### Requirement: R3.2 — The I/O wait has an escape
A waiter allowed to probe and blocked only by I/O pressure SHALL be admitted when the queue has waited with reason
`io-pressure` without a break for `admission_io_escape_after_min` (default 20) and no slot is held by a `run` job that
the I/O rule gates (R1.1, R1.2; a held slot without a json counts as one; a `hold` does not). It SHALL print one stderr
line, its ledger admission SHALL say `io_escape: true`, and every other rule SHALL still apply.
A short job or an install SHALL NOT be admitted through the escape while the first waiter of the cpu pool arrived before
it, is reserved and has the slots it needs free, whatever reason its last poll recorded.

#### Scenario: A reserved head takes the escape before a short job or an install
- **GIVEN** a reserved cpu head, the escape time passed, a short job (or an install) queued after it, and a `run` job
  holding the only cpu slot
- **WHEN** that job ends and the short job or the install polls before the head does
- **THEN** it keeps waiting, the head is admitted through the escape first

#### Scenario: A reserved head without a free slot keeps nobody from the escape
- **GIVEN** the escape time passed, a `hold` job holding the only cpu slot and a reserved cpu head waiting for it
- **WHEN** a short job polls
- **THEN** it is admitted through the escape

#### Scenario: The escape admits one job when nothing of the semaphore runs
- **GIVEN** the I/O limit 30, `full avg60=80.00` that never falls, `admission_io_escape_after_min` 0.02 and no job holding
  a slot
- **WHEN** jobs A and B are queued in that order
- **THEN** A starts within a few seconds after the escape time with one stderr line, B keeps waiting while A runs,
  B starts within two polls after A ends, and the ledger has `io_escape: true` on both admissions

#### Scenario: No escape while a run job holds a slot
- **GIVEN** the same pressure and escape time, and a `run` install holding a slot of the rest group
- **WHEN** a test job has waited three times the escape time
- **THEN** it is still waiting with reason `io-pressure`

#### Scenario: A running lint does not keep the escape shut
- **GIVEN** the same pressure and escape time, and a `run` lint holding a slot of the rest group
- **WHEN** a test job waits past the escape time
- **THEN** it is admitted through the escape

#### Scenario: A hold does not keep the escape shut
- **GIVEN** the same pressure and escape time, and a `hold` job holding a cpu slot
- **WHEN** a test job waits past the escape time
- **THEN** it is admitted through the escape

### Requirement: R3.3 — An escape does not restart the escape clock, and memory pressure stays uncapped
Only an admission in which the I/O rule passed SHALL restart the `io-pressure` wait clock; an escape SHALL NOT. The
clock SHALL measure how long the I/O reading has been above the limit with a job under the rule waiting: each poll of
such a job that did not pass the rule SHALL renew it, even if the job found no free slot. Memory pressure SHALL keep
waiting without a cap and without an escape.

#### Scenario: The next waiter escapes as soon as the escaped job ends
- **GIVEN** the escape scenario of R3.2 with A running through the escape and B waiting
- **WHEN** A ends while the I/O pressure stays at 80
- **THEN** B is admitted within two polls, with `io_escape: true`

#### Scenario: The next waiter escapes after a long escaped job
- **GIVEN** a cpu group of one slot, the escape scenario of R3.2, and a wait record that expires after a few seconds
  without renewal
- **WHEN** A enters through the escape and runs longer than that window while B waits behind it with no free slot, and A
  then ends with the I/O pressure still at 80
- **THEN** B is admitted within two polls of A's end, with `io_escape: true`, and not after a new escape time

#### Scenario: A low reading leaves no record
- **GIVEN** the I/O limit 30, `full avg60=10.00` and a job holding the only slot
- **WHEN** a second job waits for the slot
- **THEN** no `io-wait.json` exists

#### Scenario: Memory pressure has no escape
- **GIVEN** `admission_psi_some_max_pct` 25, a user memory PSI of 60 that never falls, and the I/O escape time passed
- **WHEN** a test job waits three times the escape time
- **THEN** it is still waiting with reason `pressure`

### Requirement: R3.4 — The disk wait is bounded
A waiter that probes and has been blocked by `disk` without a break for `admission_disk_max_wait_min` (default 30)
SHALL exit 75 naming the filesystem, its free space and the minimum, SHALL record `cancelled` with reason
`disk-timeout` and SHALL leave no tombstone.

#### Scenario: Disk timeout
- **GIVEN** `admission_disk_min_free_gib` 5, a filesystem at 1 GiB and `admission_disk_max_wait_min` 0.02
- **WHEN** a test job is at the head
- **THEN** it exits 75 within a few seconds after that time, the ledger has `cancelled` with reason `disk-timeout`, and no
  tombstone of its key exists

### Requirement: R3.5 — Both bounds are above zero
`admission_io_escape_after_min` and `admission_disk_max_wait_min` SHALL be above 0; 0 or any invalid value SHALL fall
back to the default with one stderr line per process.

#### Scenario: A zero bound falls back
- **GIVEN** `admission_io_escape_after_min` 0
- **WHEN** any `heavy-job run` starts
- **THEN** stderr has one line saying the value is not valid and 20 is used

### Requirement: R4.1 — Status prints the readings and why a job would wait
`heavy-job status` SHALL print the I/O reading (`full` and `some` avg60) with its limit or «regla desactivada», and the
free space of `$HOME` and of each distinct filesystem of a queued ticket's directory with its minimum. The weight-1
admission line of each group SHALL give reason `io-pressure` or `disk` when that rule blocks, and the rest group's line
SHALL say whether an install would wait for I/O. A missing reading SHALL be shown as «sin lectura», never as 0.

#### Scenario: Status says why
- **GIVEN** the I/O limit 30 and `full avg60=45.00`
- **WHEN** `heavy-job status` runs
- **THEN** it prints the 45 and the 30, and the weight-1 line says it would not be admitted for I/O pressure

### Requirement: R4.2 — Status says since when the queue waits on I/O or disk
While the queue waits on I/O pressure or on disk, `status` SHALL say for how many minutes and since when, and when the
escape (R3.2) or the disk timeout (R3.4) applies. `status --json` SHALL carry `io` (reading, source, limit), `disk` (per
filesystem: path, free GiB, free %, blocking), `admission.io_wait` (`since`, `minutes`, `escape_after_min`) and
`admission.disk_wait` (`since`, `minutes`, `timeout_after_min`).

#### Scenario: Status says for how long
- **GIVEN** the I/O rule blocking and `io-wait.json` with `since` 120 s ago and `last` now
- **WHEN** `heavy-job status --json` runs
- **THEN** `admission.io_wait.minutes` is about 2 and `escape_after_min` is the configured value

#### Scenario: Status says how long the queue waits on disk
- **GIVEN** the disk rule blocking and `disk-wait.json` with `since` 300 s ago and `last` now
- **WHEN** `heavy-job status --json` runs
- **THEN** `admission.disk_wait.minutes` is about 5 and `timeout_after_min` is the configured value

### Requirement: R5.1 — Waits are measured by reason
The ledger's `admitted` and `cancelled` events SHALL carry `waits`, the seconds the job waited for each block reason;
`admitted` SHALL carry `io_escape: true` when the job entered through the escape. `heavy-job report` (text and
`--json`) SHALL give, per reason, the jobs that waited for it, the total hours and the median minutes per job, plus the
number of I/O escapes and of disk timeouts.

#### Scenario: The ledger knows why a job waited
- **GIVEN** a job that waited about 3 s on `io-pressure` and was then admitted
- **WHEN** the ledger is read
- **THEN** its `admitted` event has `waits` with `io-pressure` ≥ 2 and no `io_escape`

#### Scenario: A cancelled job keeps its waits
- **GIVEN** a job stopped with SIGTERM after 3 s waiting on `disk`
- **WHEN** the ledger is read
- **THEN** its `cancelled` event has `waits` with `disk` ≥ 2

#### Scenario: Report sums by reason
- **GIVEN** a ledger with two admitted jobs that waited 600 s and 1200 s on `io-pressure`, one of them escaped
- **WHEN** `heavy-job report --json` runs
- **THEN** `waits["io-pressure"]` has 2 jobs, 0.5 hours and a median of 15 min, and `io_escapes` is 1

### Requirement: R5.2 — Samples carry I/O pressure and free disk
`heavy-job sample` SHALL record `io_some_avg60`, `io_full_avg60`, `disk_home_free_gib` and `disk_home_free_pct` (null
when unreadable). `heavy-job samples` SHALL print p50, p90 and max of `io_full_avg60`, the minimum free disk and the
share of samples above the configured I/O limit.

#### Scenario: Samples carry the disk
- **GIVEN** fake I/O and disk readings
- **WHEN** `heavy-job sample` runs
- **THEN** the new line has the four new fields with those values

### Requirement: R6.2 — heavy-job never dies of a half-done install
When run as a program, `heavy-job` SHALL catch an `ImportError` from its modules, wait `$HEAVY_JOB_IMPORT_RETRY_S`
(default 1 s) and re-exec itself once. A second failure SHALL print one stderr line naming the module and saying the
install is incomplete, and SHALL exit 70. When loaded as a module it SHALL re-raise the error unchanged.

#### Scenario: A missing module ends with a clear message
- **GIVEN** a copy of `heavy-job` whose `lib/` lacks `heavy_job_policy.py`, and `$HEAVY_JOB_IMPORT_RETRY_S` 0.1
- **WHEN** `heavy-job status` runs from that copy
- **THEN** it exits 70 after one retry, stderr has one line naming `heavy_job_policy`, and no traceback

#### Scenario: Loaded as a module it still raises
- **GIVEN** the same copy
- **WHEN** a test loads it with `SourceFileLoader`
- **THEN** `ImportError` is raised and nothing is re-executed

### Requirement: R7 — Tests never read the real machine and the promises are registered
`$HEAVY_JOB_IO_PRESSURE` and `$HEAVY_JOB_DISK_FAKE` SHALL replace the real readings, and the test sandbox SHALL point
both at missing paths by default. The `heavy-jobs` behaviour contract SHALL register every requirement of R1.1 to R6.2 with its tests.
The heavy-job docstring and `global/rules/trabajos-pesados.md` SHALL describe the new rules, their keys and the escape.

#### Scenario: The sandbox defaults hold
- **WHEN** the package `scripts.toolkit.tests` is imported
- **THEN** both variables name paths that do not exist, and `LooseScriptProtectionTest` checks them
