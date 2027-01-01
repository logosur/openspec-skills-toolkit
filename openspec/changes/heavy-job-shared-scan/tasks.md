# Tasks — heavy-job-shared-scan

- [x] 1. Shared scan and persisted verdicts, with tests.
- [x] 2. CPU admission, its escape and its line in `status`, with tests.
- [x] 3. Targeted Playwright as `browser`, with tests.
- [x] 4. Rule text, defaults and behaviour contract.
- [x] 5. Affected tests in the cloud.
- [x] 6. Static analysis with a worker per core: heavy for `classify` and the gate, held by the CPU rule in the rest group, with
  tests on both sides. A cloud preflight that finds no room is skipped, not failed.
- [x] 7. What someone who did not write 6 found: the heavier command beside it decides, an escape clock per group, a preflight
  that ran and failed is a failure, names that analyse nothing stay light. Cases in `test_heavy_job_refutation_static.py`.
- [ ] 8. Affected tests of 6 and 7 in the cloud, and its install.
