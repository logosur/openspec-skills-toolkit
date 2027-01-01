# heavy-job-shared-scan Specification

## Purpose

TBD - created by archiving change heavy-job-shared-scan. Update Purpose after archive.

## Requirements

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
files or nothing to analyse they SHALL stay light. The rest group SHALL have its own escape clock.

#### Scenario: Static analysis in the rest group
- **GIVEN** the limit 50 and `some avg60=80`, and `vendor/bin/phpstan analyse` waiting in the rest group with `cpu-pressure`
- **WHEN** `heavy-job run --kind lint -- npx eslint src` arrives
- **THEN** it starts at once, and the analysis starts when the reading goes below the limit

#### Scenario: The analyses do not delay the suites
- **GIVEN** the reading above the limit, and a suite waiting before three analyses arrive
- **WHEN** the escape time of the suite is over
- **THEN** the suite starts, however many analyses went in by their own escape

### Requirement: R1.5 — What goes with a static analysis decides
A command SHALL be judged first as if static analyses did not exist, and keep that verdict when it is not light. Only a light
one SHALL be searched for an analysis, together with what runs beside it in the same container. In a Python script its name
SHALL count only as the program of a call that starts one; in a PHP or Node script it SHALL NOT count.

#### Scenario: A suite beside the analysis
- **GIVEN** the command `vendor/bin/phpstan analyse && vendor/bin/phpunit`, also inside `docker run --rm`
- **WHEN** it is launched with `--kind lint` or with no kind
- **THEN** it takes the compile-and-test group as `tests`

#### Scenario: Something heavier after the container
- **GIVEN** the command `docker compose run --rm api sh -c "phpstan analyse && phpunit" && npx playwright test`
- **WHEN** it is classified
- **THEN** it is `e2e`, as it was without the analysis

#### Scenario: A script that only searches for the word
- **GIVEN** a Python script with `if 'phpstan' in line:` and no call that runs it
- **WHEN** `python3 <script>` is launched
- **THEN** it is light, and with `subprocess.run(['phpstan', 'analyse'])` in it, `lint`

### Requirement: R1.6 — A cloud preflight without room is not a failure
A check of the recipe that never started for lack of room SHALL be skipped, saying so, and keep its turn for the next request.
One that ran and failed SHALL stop the request, whatever its code.

#### Scenario: The check itself ends with 75
- **GIVEN** a preflight command that starts and exits 75
- **WHEN** the suite is requested
- **THEN** the request stops with `PREFLIGHT_FAILED`
