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

### Requirement: An attached job stops, whole, when its launcher dies

With `pdeathsig` true (default), `heavy-job run` and `heavy-job hold` SHALL stop EVERY process of the job's scope
(SIGTERM, a short grace, SIGKILL) when their launcher dies, also by SIGKILL, and free the slot. `--detach` SHALL
start no watcher. With `pdeathsig` false only the command receives SIGTERM. The README, the rule and `heavy-job --help`
SHALL say that a job dies with the session that launched it and that `--detach` survives.

#### Scenario: how the watcher behaves

- **GIVEN** a job with a watcher
- **WHEN** it waits
- **THEN** it blocks on descriptors, stops only what carries the job's mark or runs in its exact unit (never the
  cgroup of the app) and leaves quietly when the job ends; the launcher of `run` is its wrapper, the launcher of
  `hold` is the nearest ancestor named `claude`, and with none nothing is watched

#### Scenario: the wrapper is killed

- **GIVEN** `heavy-job run -- CMD` where CMD is a shell that starts a `sleep` and waits for it
- **WHEN** the wrapper receives SIGKILL
- **THEN** CMD and its `sleep` end within a few seconds, the scope is inactive and the next `run --no-wait` gets the slot

#### Scenario: the session of a hold dies

- **GIVEN** a `hold` launched from a session process, whose command left a child
- **WHEN** that session process dies
- **THEN** the command and its child end and the slot is free

#### Scenario: a job that ends on its own

- **GIVEN** a `run` whose command ends
- **WHEN** it returns
- **THEN** no guard is left, nothing is reported as left over and no stop is logged

#### Scenario: switched off

- **GIVEN** `pdeathsig` false
- **WHEN** the wrapper receives SIGKILL
- **THEN** no guard exists and the children of CMD keep running

#### Scenario: detached

- **GIVEN** `heavy-job run --detach -- CMD`
- **WHEN** the job runs
- **THEN** it has no guard and survives the session that launched it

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

#### Scenario: status says for how long

- **GIVEN** a test job that has waited on pressure for 7 minutes and is still waiting
- **WHEN** a session runs `heavy-job status`
- **THEN** it prints that the queue has waited on pressure for 7 minutes and that there is no cap and no automatic skip;
  `--json` carries `admission.pressure_wait` with `since` and `minutes`; the wait itself is never cut short

#### Scenario: the record ends with the wait

- **GIVEN** a waiting job and then pressure that falls
- **WHEN** the job is admitted
- **THEN** the record of since when it waited is deleted, and a record that nobody renewed for 90 seconds is not reported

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

### Requirement: A hold by memory has a cap and a truthful notice

After `revive_memory_hold_max_min` minutes (30; 0 = no cap) held by memory, `revive` SHALL let through at most one
supervisor per pass despite WAIT, unless the memory pressure (PSI some avg10) is above `admission_psi_some_max_pct`,
in which case it stays held and says so. While held, the watchdog's notice of a dead supervisor SHALL name that cause
and ask for no action. A held pass SHALL still spend no attempt.

#### Scenario: held for less than the cap

- **GIVEN** held by memory for 10 minutes and a cap of 30
- **WHEN** the task runs `revive --json` with two dead supervisors
- **THEN** `targets` is empty and the note is `HOLD-MEMORY`

#### Scenario: held past the cap

- **GIVEN** held by memory for 40 minutes, WAIT, pressure 2 % and two sessions to wake
- **WHEN** the task runs `revive --json` twice
- **THEN** each pass returns exactly one target, with a `RELEASE-MEMORY` note, and the other has 0 attempts and a `DEFER` note

#### Scenario: pressure above the limit

- **GIVEN** held for 90 minutes and pressure 40 % against a limit of 25 %
- **WHEN** the task runs `revive --json`
- **THEN** `targets` is empty and the note says the cap does not apply, with both numbers

#### Scenario: no reading on UNKNOWN

- **GIVEN** held for 90 minutes and an UNKNOWN verdict without a pressure reading
- **WHEN** the task runs `revive --json`
- **THEN** `targets` is empty (a reading that stalls is the worst moment to wake anybody)

#### Scenario: the notice says the real cause

- **GIVEN** a dead supervisor whose revive is held by memory, past the watchdog's alert grace
- **WHEN** `watchdog --notify` runs
- **THEN** the notice says the revive has been held by memory for N minutes, that it will wake by itself and that nothing
  has to be done, and does not tell anyone to open the app; with no hold the old notice stays

#### Scenario: memory back

- **GIVEN** a hold on record and memory GO
- **WHEN** the task runs `revive --json`
- **THEN** the record of the hold is deleted and only `revive_max_per_pass` applies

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

### Requirement: Test files of this change are safe however they are started

Each test file new or touched by this change SHALL import the suite's safety defaults itself, before any other import
of the repository, so that starting it as a script (not through the package) creates no real systemd scope or unit,
reads no machine pressure and changes no real oomd preference. The defaults SHALL include the detached launcher
(`setsid`).

#### Scenario: loose run with a marked fake systemd-run

- **GIVEN** a file of this change that starts jobs, run as a script, and a marked fake `systemd-run` in the environment
- **WHEN** the file runs
- **THEN** the fake is never called (without the import the same run calls it dozens of times)

