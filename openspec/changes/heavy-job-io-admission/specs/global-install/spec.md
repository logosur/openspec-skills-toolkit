## ADDED Requirements

### Requirement: R6.1 — Module files are written before the pieces that import them
`install` SHALL write every created or updated file whose destination has a path component named `lib` before any
other created or updated file, keeping sorted order within each of the two groups. Removals SHALL stay after both
groups. The plan that `--dry-run` prints SHALL NOT change. A change of a heavy-job module SHALL keep every name that the
previous `heavy-job` imports, so that an old script started during the install still loads the new modules.

#### Scenario: The library lands before its script
- **GIVEN** a module that installs `scripts/heavy-job` (mode 0755), `scripts/lib/heavy_job_policy.py` and
  `hooks/heavy-job-gate`, all with new content
- **WHEN** `install` runs and the order of the atomic writes is recorded
- **THEN** `scripts/lib/heavy_job_policy.py` is written before `hooks/heavy-job-gate` and `scripts/heavy-job`

#### Scenario: A library installed as an executable is still first
- **GIVEN** a module file `scripts/lib/x.py` with mode 0755 and a script `scripts/a` with new content
- **WHEN** `install` runs
- **THEN** `scripts/lib/x.py` is written first
