# heavy-job-cpu-escape Specification

## Purpose

TBD - created by archiving change route-by-capacity. Update Purpose after archive.

## Requirements

### Requirement: LR13 — The CPU escape looks at what the jobs use
With the CPU above `admission_cpu_some_max_pct` for `admission_cpu_escape_after_min`, one waiting job SHALL start when the gated
`run` jobs that hold slots (those counted today) use together less than `admission_cpu_escape_jobs_max_pct` (default 25) of the
CPU of the whole machine. 0 SHALL mean that any of them keeps the escape shut. After each start the clock SHALL begin again. The
I/O escape SHALL go on counting jobs as it does today.

#### Scenario: A light job no longer shuts it
- **GIVEN** the CPU above the limit for longer than the escape time, and one job in a slot that uses 5 % of the machine
- **WHEN** another job waits with a free slot
- **THEN** it starts, and the ledger marks it `cpu_escape`

#### Scenario: A job that is the cause keeps it shut
- **GIVEN** the same with a job that uses 60 % of the machine
- **THEN** the second job keeps waiting with `cpu-pressure`

#### Scenario: An emulator held
- **GIVEN** the same with only a `hold` job
- **THEN** the escape opens, as today

### Requirement: LR17 — Without a good reading, a job counts as busy
A job without information, one measured for less than 10 seconds, and one with a container client in its process tree (what it
runs hangs from another process) SHALL count as busy for the CPU escape.

#### Scenario: No reading
- **GIVEN** a held slot without information
- **THEN** the second job keeps waiting

#### Scenario: A suite in a container
- **GIVEN** a job whose tree has `docker exec` or `docker run` and uses almost no CPU
- **THEN** the second job keeps waiting

### Requirement: LR18 — The escapes are for who waits
A job with `--no-wait` SHALL NOT renew the clocks of the CPU and I/O escapes and SHALL NOT start through them: it has another way,
and its next try would take the emergency exit from a job that waits.

#### Scenario: Only tries
- **GIVEN** a saturated CPU, an empty queue and a try with `--no-wait` every minute
- **WHEN** the escape time passes
- **THEN** every try exits 75
