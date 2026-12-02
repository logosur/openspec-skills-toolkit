# heavy-job-priority Specification

## Purpose

Makes every command that `heavy-job` launches run at a lowered CPU and disk priority, tunable with the `nice`,
`io_priority` and `nice_by_kind` settings. It exists because a heavy build inside its slot froze the desktop; with the
lowered priority a job is as fast as before on an idle machine, and the desktop goes first when someone is using it.

## Requirements

### Requirement: Launched commands start with lowered CPU priority

`priority_hook` and `priority_settings` in `global/scripts/heavy-job` SHALL lower the CPU niceness of the command that
`cmd_run` (before `exec`, in the child) and `cmd_hold` (just before `exec`) launch, by `nice` (default 10) on top of the
niceness the process already has, capped at 19. `nice` 0 SHALL leave it untouched. `nice_by_kind[<kind>]`, when the
job's resolved kind is a key, SHALL replace `nice` for that job. A niceness the process already exceeds SHALL never be
lowered. Children of the command SHALL inherit it. `run --detach` SHALL apply it through the same `cmd_run` in the
detached runner, whichever back end (systemd unit or setsid) started that runner.

#### Scenario: Default niceness is raised by ten

- **GIVEN** no `nice` in the `heavy-job` config and a parent of niceness N
- **WHEN** `heavy-job run -- sh -c 'nice'` runs
- **THEN** it prints `min(19, N + 10)`
- **AND** a grandchild started by that command (`sh -c 'sh -c nice'`) prints the same value

#### Scenario: nice 0 leaves niceness untouched

- **GIVEN** config `nice: 0` and a parent of niceness N
- **WHEN** `heavy-job run -- sh -c 'nice'` runs
- **THEN** it prints N

#### Scenario: A configured value replaces the default

- **GIVEN** config `nice: 5` and a parent of niceness N
- **WHEN** `heavy-job run -- sh -c 'nice'` runs
- **THEN** it prints `min(19, N + 5)`

#### Scenario: nice_by_kind replaces nice for that kind only

- **GIVEN** config `nice_by_kind: {"emulator": 0}` and a parent of niceness N
- **WHEN** `heavy-job hold --kind emulator -- sh -c 'nice'` and `heavy-job run --kind build -- sh -c 'nice'` run
- **THEN** the first prints N and the second prints `min(19, N + 10)`

#### Scenario: hold lowers priority like run

- **GIVEN** the default config
- **WHEN** `heavy-job hold -- sh -c 'nice'` runs
- **THEN** it prints `min(19, N + 10)`

#### Scenario: Niceness never goes down

- **GIVEN** `heavy-job` itself started with niceness N + 15 and config `nice: 10`
- **WHEN** it runs `sh -c 'nice'`
- **THEN** the command prints `min(19, N + 15)`, not a lower value

#### Scenario: A detached job gets the same priority

- **GIVEN** the setsid back end and the default config
- **WHEN** `heavy-job run --detach -- sh -c 'nice; ionice -p $$'` is launched and awaited
- **THEN** the job's output and its log start with `min(19, N + 10)`
- **AND** the output reports best-effort level 7 when `ionice` exists

### Requirement: Launched commands start with lowered I/O priority

The same hook SHALL set the I/O priority of the launched command to the best-effort class at level `io_priority`
(default 7) through the `ioprio_set` system call, resolved in the parent so the child only makes system calls. `null`
SHALL leave I/O priority untouched. A process already in the idle class, or already best-effort at an equal or lower
priority, SHALL be left as it is. A missing syscall number for the architecture, a missing libc or a refused call SHALL
be skipped silently and the job SHALL still run. Children SHALL inherit it.

#### Scenario: Default is best-effort level 7

- **GIVEN** the default config and `ionice` installed
- **WHEN** `heavy-job run -- sh -c 'ionice -p $$'` (and the same with `hold`) runs
- **THEN** it prints `best-effort: prio 7`

#### Scenario: A configured level is used

- **GIVEN** config `io_priority: 5` and `ionice` installed
- **WHEN** `heavy-job run -- sh -c 'ionice -p $$'` runs
- **THEN** it prints `best-effort: prio 5`

#### Scenario: null leaves I/O priority untouched

- **GIVEN** config `io_priority: null`, `nice: 0` and `ionice` installed
- **WHEN** `heavy-job run -- sh -c 'ionice -p $$'` runs
- **THEN** it prints exactly what `ionice -p <parent pid>` prints for the parent

### Requirement: Invalid priority settings fall back without aborting the job

`priority_settings` SHALL accept `nice` and `nice_by_kind` values only as integers 0-19 (booleans excluded),
`nice_by_kind` only as an object, and `io_priority` only as an integer 0-7 or `null`. Any other value SHALL use the
default (or no override for that kind), print one line to stderr naming it, and let the job run. The job's exit code,
output, slot accounting, `HEAVY_JOB_ID` propagation and orphan cleanup SHALL be unchanged.

#### Scenario: Text nice falls back to the default

- **GIVEN** config `nice: "fast"`
- **WHEN** `heavy-job run -- sh -c 'nice; exit 7'` runs
- **THEN** it prints `min(19, N + 10)`, exits 7 and writes exactly one `heavy-job` line to stderr

#### Scenario: Out-of-range nice falls back to the default

- **GIVEN** config `nice: 40`
- **WHEN** the same command runs
- **THEN** the result is the same as for a text value

#### Scenario: A bad nice_by_kind entry falls back to the default

- **GIVEN** config `nice_by_kind: {"job": 99}` and a job of kind `job`
- **WHEN** the same command runs
- **THEN** it prints `min(19, N + 10)`, exits 7 and writes exactly one `heavy-job` line to stderr

#### Scenario: An out-of-range io_priority falls back to the default

- **GIVEN** config `io_priority: 12` and `ionice` installed
- **WHEN** `heavy-job run -- sh -c 'ionice -p $$'` runs
- **THEN** it prints `best-effort: prio 7` and writes exactly one `heavy-job` line to stderr
