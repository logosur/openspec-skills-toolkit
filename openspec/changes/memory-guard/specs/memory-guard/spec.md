## ADDED Requirements

### Requirement: Attached jobs run in their own user scope

`heavy-job run` and `heavy-job hold` without `--detach` SHALL start the command in its own transient user scope
`heavy-job-run-<id>.scope` when a user systemd is reachable, with the cgroup properties of detached units. The
command SHALL keep its pid, terminal output, exit code, job mark, slot fds and priority.

#### Scenario: run starts the command in a scope

- **GIVEN** a reachable user systemd (a fake `systemd-run` that records its arguments and execs the command)
- **WHEN** a session runs `heavy-job run -- CMD` and CMD exits 3 after printing a line
- **THEN** the recorded call has `--user --scope --unit=heavy-job-run-<id>.scope` and the `CPUWeight`, `MemoryHigh`
  and `IOWeight` properties, the line reaches the session's output, the exit code is 3 and CMD saw `HEAVY_JOB_ID`

#### Scenario: hold execs into a scope

- **GIVEN** the same fake and a probe that succeeds
- **WHEN** a session runs `heavy-job hold -- CMD`
- **THEN** CMD runs through `systemd-run --user --scope` in the same pid that holds the slot

#### Scenario: no user systemd behaves as before

- **GIVEN** `scope` false, or no `systemd-run`, or no user bus
- **WHEN** a session runs `heavy-job run -- CMD`
- **THEN** CMD runs as a plain child and no `systemd-run` is called

#### Scenario: a scope that cannot be created falls back

- **GIVEN** a `systemd-run` that exits 1 without running anything
- **WHEN** a session runs `heavy-job run -- CMD`
- **THEN** CMD runs once as a plain child, its own exit code is returned and stderr says the scope failed

#### Scenario: a systemd-run that never answers does not hold the slot

- **GIVEN** a `systemd-run` that hangs without creating the scope and `scope_start_timeout_s` 1
- **WHEN** a session runs `heavy-job run -- CMD`
- **THEN** within the limit the hung `systemd-run` is stopped by its pid, stderr says it did not answer, CMD runs
  exactly once as a plain child with its own exit code, and the slot is free afterwards; `hold` does the same with its
  probe

#### Scenario: detached and nested jobs are not scoped

- **GIVEN** a detached runner, or a `run` typed inside a held slot of the same pool
- **WHEN** it starts the command
- **THEN** no scope is created

### Requirement: An attached job stops when its wrapper dies

`heavy-job run` SHALL ask the kernel to send SIGTERM to the command when the wrapper dies, unless `pdeathsig` is
false. `hold` and `--detach` SHALL NOT set it.

#### Scenario: the wrapper is killed

- **GIVEN** `heavy-job run -- CMD` with CMD sleeping
- **WHEN** the wrapper receives SIGKILL
- **THEN** CMD ends within a few seconds

#### Scenario: switched off

- **GIVEN** `pdeathsig` false
- **WHEN** the wrapper receives SIGKILL
- **THEN** CMD keeps running

### Requirement: Admission waits on user memory pressure and app size

A compile-and-test job SHALL NOT be admitted while the user's memory pressure (PSI some avg10) is above
`admission_psi_some_max_pct`, or the app's scopes use more of MemTotal than `admission_app_scope_max_pct`. A value
of 0 SHALL turn its rule off. Light-pool jobs SHALL NOT be held by these rules.

#### Scenario: high pressure holds a test job

- **GIVEN** the user pressure file says some avg10 40 and the limit is 25
- **WHEN** a test job asks for a free slot with `--no-wait`
- **THEN** it exits 75 and stderr names the pressure and both numbers

#### Scenario: the app is too large

- **GIVEN** app scopes using 70 % of MemTotal and `admission_app_scope_max_pct` 60
- **WHEN** a test job asks for a free slot with `--no-wait`
- **THEN** it exits 75 and stderr names the app's share and the limit

#### Scenario: no other job is running

- **GIVEN** high pressure and no other heavy job
- **WHEN** a test job asks for a slot
- **THEN** it still waits: pressure applies with or without other jobs

#### Scenario: light jobs and rules switched off

- **GIVEN** high pressure
- **WHEN** an install job asks for a light slot, or both limits are 0
- **THEN** the job is admitted

#### Scenario: status says why

- **GIVEN** high pressure
- **WHEN** a session runs `heavy-job status`
- **THEN** it prints the pressure reading and that a new job would wait for pressure; `--json` carries `pressure`

### Requirement: Revival is staggered and admitted by memory

`supervisor-lock revive` SHALL plan no target while `heavy-job memory --need <revive_memory_need_pct>` answers WAIT
or UNKNOWN or does not answer in time, and SHALL return at most `revive_max_per_pass` targets when that is above 0. A target held back SHALL
keep its attempts.

#### Scenario: memory WAIT

- **GIVEN** two dead supervisors and a `heavy-job` that answers WAIT
- **WHEN** the task runs `supervisor-lock revive --json`
- **THEN** `targets` is empty, a note starts with `HOLD-MEMORY` and `revive.json` gains no attempt

#### Scenario: cap of one

- **GIVEN** two dead supervisors, memory GO and `revive_max_per_pass` 1
- **WHEN** the task runs `revive --json` twice, the second after the first target revived
- **THEN** the first pass returns one target and a `DEFER` note; the deferred one has 0 attempts and is the target of
  the second pass

#### Scenario: defaults behave as today

- **GIVEN** `revive_max_per_pass` 0 and memory GO
- **WHEN** the task runs `revive --json` with three dead supervisors
- **THEN** it returns the three targets

#### Scenario: no answer in time

- **GIVEN** a `heavy-job` whose memory reading does not answer within the gate's timeout
- **WHEN** the task runs `revive --json`
- **THEN** `targets` is empty and a note starts with `HOLD-MEMORY UNKNOWN`

#### Scenario: heavy-job missing

- **GIVEN** no `heavy-job` binary
- **WHEN** the task runs `revive --json`
- **THEN** targets are planned as today and a note starts with `NOGATE-MEMORY`

### Requirement: Memory samples are recorded and summarised

`heavy-job sample` SHALL append one JSON line with user pressure, RAM, swap, app scope size, session processes and
running jobs to a rotated state file, and SHALL exit 0 even when a source is unreadable. `heavy-job samples` SHALL
summarise the series and the largest session count that stayed under the pressure limit.

#### Scenario: one sample per pass

- **GIVEN** synthetic meminfo, pressure and a fake cgroup tree with an app scope
- **WHEN** `heavy-job sample` runs twice
- **THEN** the file has two lines with `psi_some`, `app_scope_kib` and `session_procs`

#### Scenario: rotation

- **GIVEN** `samples_max_lines` 3 and a file with 3 lines
- **WHEN** `heavy-job sample` runs
- **THEN** the old lines are in `.1` and the file has one line

#### Scenario: summary

- **GIVEN** samples with 4 sessions at 5 % pressure and 9 sessions at 40 %
- **WHEN** `heavy-job samples --json` runs with the limit 25
- **THEN** it reports both buckets and `fits` 4

#### Scenario: the watchdog runs it

- **GIVEN** an install with the `heavy-jobs` and `supervision` modules
- **WHEN** the watchdog service is rendered
- **THEN** it has an `ExecStart=-` line running `heavy-job sample`, and none without `heavy-job`

### Requirement: The app's oomd preference is opt-in and runtime only

`heavy-job oom-avoid status|apply|reset` SHALL read or set `ManagedOOMPreference` at runtime on the user units that
match `oom_avoid_globs`. With `oom_avoid` true, `run` and `hold` SHALL apply it once their job is scoped and reset it
when no other job RUNS. A job runs when it holds a slot; a detached unit that only waits for its turn holds none and
SHALL NOT count. It SHALL be off by default.

#### Scenario: off by default

- **GIVEN** the toolkit defaults
- **WHEN** a job runs in its scope
- **THEN** `systemctl` is never called

#### Scenario: apply and reset around a job

- **GIVEN** `oom_avoid` true, a fake `systemctl` and a fake tree with an app scope and the shell service
- **WHEN** a job runs and ends with no other job alive
- **THEN** the fake saw `set-property --runtime <app scope> ManagedOOMPreference=avoid` for each match, then the same
  with `none`

#### Scenario: another job that runs keeps it on

- **GIVEN** `oom_avoid` true and a second job that runs (its unit is alive and it holds a slot)
- **WHEN** the first job ends
- **THEN** no reset is sent

#### Scenario: units that only wait for their turn do not keep it on

- **GIVEN** `oom_avoid` true and detached units alive that wait in the queue (a unit and no slot held)
- **WHEN** a job runs and ends
- **THEN** the preference is reset when it ends, as if no other job existed

#### Scenario: status and dry run

- **GIVEN** the fake tree
- **WHEN** a session runs `heavy-job oom-avoid status` and `heavy-job oom-avoid apply --dry-run`
- **THEN** status lists each matching unit with its preference and the owner check; the dry run prints the lines and
  calls nothing
