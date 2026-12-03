# Tasks — memory-wait-audit

## 1. Memory admission in heavy-job

- [x] 1.1 Add `heavy-job memory` (`read_pressure`, `read_loadavg`, `memory_holders`, `memory_verdict`,
      `collect_memory`, `cmd_memory`) with test injection `HEAVY_JOB_PRESSURE`, `HEAVY_JOB_LOADAVG`, `HEAVY_JOB_CPUS`,
      `HEAVY_JOB_PROC_ROOT`; exit codes 0 GO, 75 WAIT, 3 UNKNOWN, 2 usage.
      Check: `scripts/toolkit/tests/pieces/test_heavy_job_memory.py` (verdict, failure paths, holders) passes.
- [x] 1.2 Add `memory_reserve_pct` 15, `memory_psi_some_max_pct` 10 and `memory_top_holders` 10 to
      `global/config/heavy-job.json` and to the code defaults; out-of-range values fall back with a warning; no swap key.
      Check: the config and fallback tests pass.
- [x] 1.3 `--wait` with `--max-wait` and `--interval`.
      Check: the wait tests (freed during the wait, expiry, immediate GO) pass.

## 2. Waiting procedure and audit brief

- [x] 2.1 Write the procedure in the heavy-job docstring and show it in `heavy-job memory --help`; write the fixed audit
      brief printed by `--brief`.
      Check: the brief and help tests pass.
- [x] 2.2 One line in `global/rules/trabajos-pesados.md`, one paragraph in
      `global/skills/supervisa-sesiones/reference/piezas-opcionales.md` with its reload entry in `cambios.md`, the README
      module row, two contract probes.
      Check: `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py` pass.

## 3. Checks

- [x] 3.1 Run locally only the touched test files (`test_heavy_job_memory.py`, `test_heavy_job.py`,
      `test_toolkit_config.py`).
      Check: they pass.
- [x] 3.2 The full suite in the cloud (`cloud-tests request --suite full --ref <pushed branch>`) after the branch is
      integrated and pushed by whoever integrates it.
      Check: a green `cloud-tests result <run>` for the integrated commit.
      Evidence: run `20261203-050126-12e4` on the integrated develop commit `f376a5c`: 3144 tests, 0 failures,
      0 errors.
- [ ] 3.3 **[prod-verify]** On the real laptop, before opening several local sessions (task 8.3 of
      `supervisor-subprojects`): run `heavy-job memory --need <PCT>`; on WAIT follow the procedure, launch one audit
      agent with the brief and record its verdict and the before/after figures.
      Check: the record shows the verdicts, at most the orphans `scan` listed were stopped, and the step started only
      after GO.
