## ADDED Requirements

### Requirement: R1.1 — The waiters share one process scan
A waiter SHALL reuse a scan of the same state directory that started at most `scan_share_s` seconds ago (15; 0: never),
without its own ancestors and without processes that have ended. Only one process SHALL scan at a time. A job SHALL be
admitted only after a scan that started in that poll. Without the shared file or its lock each waiter SHALL scan alone.

#### Scenario: Simultaneous waiters
- **GIVEN** five waiters and no recent scan
- **WHEN** they poll at once
- **THEN** one scan runs and the five use it

### Requirement: R1.2 — Compile-and-test jobs wait while the CPU is saturated
With `admission_cpu_some_max_pct` above 0, a job of the compile-and-test queue SHALL wait with reason `cpu-pressure` while
`some` avg60 of `/proc/pressure/cpu` is above it. After `admission_cpu_escape_after_min` minutes above it, with no gated
`run` job holding a slot, one job SHALL be admitted. Without a reading it SHALL never block. Short and rest jobs SHALL
never wait for it, but for what R1.4 says.

#### Scenario: Saturated CPU
- **GIVEN** the limit 50 and `some avg60=80`
- **WHEN** `heavy-job run --kind tests --max-wait 1 -- ./job.sh` runs
- **THEN** it exits 75 and names `cpu-pressure`

### Requirement: R1.3 — A Playwright run is heavy
`playwright test` with files, a filter or a small directory SHALL classify as `browser`, a heavy kind the short lane
accepts. `--list`, `--help` and `--version` SHALL stay light.

#### Scenario: One spec
- **WHEN** `npx playwright test e2e/a.spec.ts` is classified
- **THEN** its kind is `browser`

### Requirement: R1.4 — A static analysis that uses every core is heavy and waits for the CPU
phpstan and psalm over a project SHALL classify as `lint`, however they are launched, and keep the rest group. While the rule
of R1.2 holds, they SHALL wait there, and the rest jobs behind them SHALL start. With one process, up to five named `.php`
files or nothing to analyse they SHALL stay light. A cloud preflight that finds no room SHALL be skipped, not failed.

#### Scenario: Static analysis in the rest group
- **GIVEN** the limit 50 and `some avg60=80`, and `vendor/bin/phpstan analyse` waiting in the rest group with `cpu-pressure`
- **WHEN** `heavy-job run --kind lint -- npx eslint src` arrives
- **THEN** it starts at once, and the analysis starts when the reading goes below the limit
