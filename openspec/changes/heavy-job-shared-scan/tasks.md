# Tasks — heavy-job-shared-scan

- [x] 1. Shared scan and persisted verdicts, with tests.
- [x] 2. CPU admission, its escape and its line in `status`, with tests.
- [x] 3. Targeted Playwright as `browser`, with tests.
- [x] 4. Rule text, defaults and behaviour contract.
- [x] 5. Affected tests in the cloud.
- [x] 6. Static analysis with a worker per core: heavy for `classify` and the gate, held by the CPU rule in the rest group, with
  tests on both sides. A cloud preflight that finds no room is skipped, not failed.
- [ ] 7. Affected tests of 6 in the cloud, and its install.
