# Tasks — heavy-job-io-admission

Rules for every task:

- Implementer: Sonnet. Write the named test first, watch it fail for the right reason, then write the code.
- Run only the check named in the task: one test file, or a class or id with `-k`, through `python3 -m unittest`.
  Never the whole suite on the machine; task 9.1 runs it in the cloud.
- Every test sets its limits in `<tmp>/config/heavy-job.json` through `CLAUDE_TOOLKIT_CONFIG_DIR`, in fractions of a
  minute where a duration is involved, as `test_heavy_job_yield.py` does. Readings come only from
  `$HEAVY_JOB_IO_PRESSURE`, `$HEAVY_JOB_DISK_FAKE` and the existing fakes.
- No existing test is edited to make it pass. Adding names to a list a test checks (task 1.1) is not a loosening. If an
  existing test breaks, the code is wrong or the spec is: stop and say which.
- `H` stands for `global/scripts/heavy-job`; `T` for `scripts/toolkit/tests/pieces/`; `R` for requirement.

Parallel groups:

- **P1** = tasks 2.1, 3.1 and 4.1. They touch disjoint files and may run at the same time, after 1.1.
- Tasks 5.1 to 7.4 all edit `H`, so they run **one after another**, in order, after P1.
- **P2** = tasks 8.1 and 8.2. They may run together after 7.4.

## 0. Base

- [x] 0.1 Read the design and check that every line it cites in `H`, `plan.py`, `apply.py`, the gate and the two
  libraries still says what the design claims. Record any anchor that moved in this file.
  - R: all. Files: none. Check: none.
  - Result: every cited anchor in `H`, `plan.py`, `apply.py`, `core.yaml`, the gate, the history and policy modules and
    the test loader still says what the design claims; none moved. R3.1 was reworded (the priority does not lift the I/O
    and disk rules) and got a scenario, whose test goes in 6.2.

## 1. Sandbox (first)

- [x] 1.1 Add `setdefault` lines to `scripts/toolkit/tests/__init__.py` so that `HEAVY_JOB_IO_PRESSURE` and
  `HEAVY_JOB_DISK_FAKE` name missing paths under `/nonexistent/heavy-job-tests/`. Add both names to the key list of
  `LooseScriptProtectionTest::test_the_package_defaults_cover_scopes_units_pressure_and_oomd`, and `test_heavy_job_io` to
  its `FILES`.
  - R7. Files: `scripts/toolkit/tests/__init__.py`, `T/test_heavy_job_scope.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_scope -k LooseScriptProtectionTest`.

## 2. Installer order (P1)

- [x] 2.1 Test first in `scripts/toolkit/tests/test_installer.py`, class `LibFirstTest`: patch `apply.write_atomic` to
  record its paths; install a fake module with `scripts/heavy-job`, `scripts/lib/heavy_job_policy.py`,
  `hooks/heavy-job-gate` and a `0755` `scripts/lib/x.py`. Both scenarios of the `global-install` delta. Then make
  `apply.install` run its create and update actions in two passes, those with a `lib` path component first.
  - R6.1. Files: `scripts/toolkit/apply.py`, `scripts/toolkit/tests/test_installer.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.test_installer`.

## 3. History fields (P1)

- [x] 3.1 Tests first in `T/test_heavy_job_history.py`, class `WaitsFoldTest`: `fold` keeps `waits` and `io_escape` of
  `admitted`, and `waits` of `cancelled`; a record without them has `waits == {}` and `io_escape is False`. Then add
  the fields to `JobRecord` and `_apply`, and the event list of the module docstring.
  - R5.1. Files: `global/scripts/lib/heavy_job_history.py`, `T/test_heavy_job_history.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_history`.

## 4. Policy ticket (P1)

- [x] 4.1 Test first in `T/test_heavy_job_policy.py`: `Ticket(ts=0, weight=1)` has `cwd == ''`, and `simulate` gives the
  same results for a trace whether its tickets carry a `cwd` or not. Then add the optional field.
  - R2. Files: `global/scripts/lib/heavy_job_policy.py`, `T/test_heavy_job_policy.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_policy`.

## 5. Readings and settings (sequential, `H`)

- [x] 5.1 Settings: new `io_settings()` with the five keys of the design table, warnings once per process; defaults in
  `CONFIG` and `global/config/heavy-job.json`. Tests in the new `T/test_heavy_job_io.py`, class `IoSettingsTest`
  (defaults; 0 and a string for the two durations fall back with one stderr line; fractions accepted).
  - R3.5, R7. Files: `H`, `global/config/heavy-job.json`, `T/test_heavy_job_io.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_io -k IoSettingsTest`.
- [x] 5.2 I/O reading: new `io_reading()` parses `/proc/pressure/io` (or `$HEAVY_JOB_IO_PRESSURE`) with
  `parse_pressure_file`, returns `full` and `some` avg60 and the source, or no reading. Class `IoReadingTest`: a fake
  file, a missing file, a file without a `full` line.
  - R1.1, R1.2, R7. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `… -k IoReadingTest`.
- [x] 5.3 Disk reading: new `disk_reading(paths)` with `os.statvfs` (or `$HEAVY_JOB_DISK_FAKE`), one entry per device.
  Class `DiskReadingTest`: two paths on one fake device give one entry; a path not in the fake file has no reading.
  - R2, R7. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `… -k DiskReadingTest`.

## 6. Admission (sequential, `H`)

- [x] 6.1 New `resource_block` (design D4) and its use in `wait_for_turn`; `io_gated` (design D2) computed at request
  and written in the ticket and the slot json. Class `IoAdmissionTest`: every scenario of R1.1 and R1.2, and the first
  two of R2.
  - R1.1, R1.2, R2. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `… -k IoAdmissionTest`.
- [x] 6.2 The same function in `admission_context.can_start` (cache key with the device) and `collect_status`; `ticket_of`
  passes `cwd`; `short_lane_block` adds `io-pressure` and `disk`. Class `IoPassByTest`: the pass-by scenario of R2, a
  short job held with reason `reserved` while a reserved cpu head waits on `io-pressure` (R3.1), and a job with the
  developer's priority that keeps waiting on `io-pressure` (R3.1, «Priority does not lift the I/O rule»).
  - R2, R3.1. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `… -k IoPassByTest`.
- [x] 6.3 The I/O escape: `pressure_wait_mark` and `pressure_wait_info` take the file name, `io-wait.json` is written by
  any group's waiter blocked on `io-pressure` and cleared only by an admission in which the I/O rule passed, and the
  escape of design D5 counting only gated `run` jobs. Class `IoEscapeTest`: every scenario of R3.2 and R3.3, and
  «waiting holds no slot» of R3.1.
  - R3.1, R3.2, R3.3. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `… -k IoEscapeTest` and `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_pressure -k
    PressureWaitTest` (unchanged, must stay green).
- [x] 6.4 The disk bound: exit 75, `left_queue('disk-timeout')` with no tombstone, and `disk-wait.json` written the same
  way as `io-wait.json`. Class `DiskTimeoutTest`: the scenarios of R3.4 and R3.5.
  - R3.4, R3.5. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `… -k DiskTimeoutTest`.

- [x] 6.5 The escape clock survives a long escaped job (R3.3): a gated job that did not pass the I/O rule renews
  `io-wait.json` each poll while the reading is above the limit, also without a free slot; the freshness window is
  `$HEAVY_JOB_WAIT_FRESH_S` (tests only, default 90). Tests in `IoEscapeTest`: the next waiter after a long escaped job,
  no record with a low reading, a record renewed by a waiter without a slot. Also `HEAVY_JOB_IMPORT_RETRIED` is removed
  from the environment once the imports succeed (`ImportGuardTest::test_the_retry_flag_does_not_reach_the_jobs`).
  - R3.3, R6.2. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_io` and `python3 -m unittest
    scripts.toolkit.tests.pieces.test_heavy_job_pressure`.

## 7. Visible and measured (sequential, `H`)

- [x] 7.1 `status` text and `--json`, `admission.io_wait` and `admission.disk_wait` included. Class `IoStatusTest`: every
  scenario of R4.1 and R4.2, and «sin lectura» with the sandbox defaults.
  - R4.1, R4.2. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `… -k IoStatusTest`.
- [x] 7.2 `waits` accumulated in `wait_for_turn`, kept in `_WAITING`, written on `admitted` and `cancelled`;
  `io_escape` on `admitted`. Class `IoLedgerTest`: the two ledger scenarios of R5.1.
  - R5.1. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `… -k IoLedgerTest`.
- [x] 7.3 `report` (`waits`, `io_escapes`, `disk_timeouts`; text and `--json`) and `sample`/`samples` (four fields,
  summary). Tests: new class `WaitsReportTest` in `T/test_heavy_job_report.py`; new class `IoSamplesTest` in
  `T/test_heavy_job_samples.py`.
  - R5.1, R5.2. Files: `H`, `T/test_heavy_job_report.py`, `T/test_heavy_job_samples.py`.
  - Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_report -k WaitsReportTest` and
    `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_samples -k IoSamplesTest`.
- [x] 7.4 The import guard (design D10). Class `ImportGuardTest` in `T/test_heavy_job_io.py`: copy `H` and its `lib/`
  without `heavy_job_policy.py` into a temporary directory; both scenarios of R6.2.
  - R6.2. Files: `H`, `T/test_heavy_job_io.py`.
  - Check: `… -k ImportGuardTest`.

## 8. Documentation and contract (P2)

- [x] 8.1 Docstring of `H`: the «Pressure admission» paragraph (also correct «compile-and-test pool only»: the short
  lane waits too), a new «I/O and disk admission» paragraph, the new environment variables and exit 70.
  `global/rules/trabajos-pesados.md`: one bullet with the two rules, their keys (off by default), the escape and the
  disk bound, and `samples`/`report` for calibration. The docstrings of `heavy_job_classifier.py`,
  `heavy_job_history.py` and `heavy_job_policy.py`: one line with the additive-names rule of R6.1.
  - R6.1, R7. Files: `H`, `global/rules/trabajos-pesados.md`, the three modules under `global/scripts/lib/`.
  - Check: `python3 scripts/validate-toolkit.py`.
- [x] 8.2 New entries in `scripts/toolkit/behaviors/heavy-jobs.yaml`, each with its tests: `HJ-IO-PRESSURE-ADMISSION`,
  `HJ-DISK-ADMISSION`, `HJ-IO-ESCAPE`, `HJ-DISK-TIMEOUT`, `HJ-IO-FAIL-OPEN`, `HJ-IO-STATUS`, `HJ-WAITS-MEASURED`,
  `HJ-IMPORT-GUARD`, `HJ-INSTALL-LIBS-FIRST`. Add `scripts/toolkit/apply.py` to its `paths`.
  - R7. Files: `scripts/toolkit/behaviors/heavy-jobs.yaml`.
  - Check: `python3 -m scripts.toolkit.behavior_check check --base origin/main`.

## 9. Verification (after 8)

- [x] 9.1 Run the whole suite in the cloud (`cloud-tests request`, then `cloud-tests wait <run> --timeout <s>`). It must
  be green, with `behavior_check` and the suite ratchet green. Then `python3 scripts/validate-toolkit.py` and
  `timeout 400 python3 scripts/privacy-check.py` locally (both light).
  - R1.1–R7. Files: none. Check: the cloud result and both local outputs, recorded here.
  - Done 2026-12-13: cloud full suite on main `8a512b8` (includes this change): all steps green, 5860 tests, 0
    failures; behaviour contracts ok (run `20261213-083403-8406`). Locally on `118d7a9`: `validate-toolkit` 0 errors,
    0 warnings; `privacy-check` 0 findings.
- [ ] 9.2 After install on a machine (its supervisor, not this change): calibrate with design D9 and record the chosen
  limits and the `samples` figures that justify them in that machine's own notes, never in this repository.
  - R5.2. Files: none in the repository. Check: the figures exist in the machine's notes.
