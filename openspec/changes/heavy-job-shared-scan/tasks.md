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
- [x] 8. The second look of 7: the analyses are looked for only in what is light without them, so nothing beside one can be lowered,
  compared with the classifier before 6 over every combination; the own 75 of a preflight comes out as 1, with no file.
- [x] 9. Affected tests of 6, 7 and 8 in the cloud, and its install, checked on the machine.
- [x] 10. A script that is not shell is no longer read as shell in the second look, which is skipped when nothing read names an
  analysis and reuses the split of the first.
- [x] 11. 10 in the cloud with the next whole round, and its install. Full cloud run of 2027-01-01: 9,826 tests; its only two reds were a sample message without the mark of the app, corrected in c2cbad9f. Installed.
