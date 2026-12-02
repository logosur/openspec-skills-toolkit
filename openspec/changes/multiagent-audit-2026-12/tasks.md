## 1. App builds cloud-only
- [x] 1.1 Classifier kind `app-build` with a table test (`test_heavy_job_app_build.py`: 43 forms that match, 40 that must not) of every form in proposal §1 and of the commands that must not match (`cat android/build.gradle`, `grep -r assembleRelease docs/`, `git log -- android/`, `./gradlew testDebugUnitTest`, `expo prebuild`, `eas build -p ios`, `gh workflow run`, `gh run download`)
- [x] 1.2 Replay the new classifier over real recent Bash commands of every project's transcripts before installing; zero hits on reading commands. Evidence: 1168 transcript files of the last 7 days, 68,737 distinct Bash commands (command plus cwd), 6 app-build hits, all Gradle `assembleRelease` builds, 0 hits on reading or inspecting commands, 0 classifier errors
- [x] 1.3 heavy-job-gate denies `app-build` wrapped or not, except excluded projects; per-project deny text (route or park-and-tell); fails open on an internal error
- [x] 1.4 heavy-job run/hold/run --detach refuse `app-build` (exit 77) except excluded projects
- [x] 1.5 cloud-tests `builds` recipe section + `build`, `build-wait`, `build-fetch` with a fake `gh` in tests (dispatch, run lookup, failure, sha256): `TestBuilds`, 20 tests
- [x] 1.6 Rules: toolkit `global/rules/trabajos-pesados.md`, the supervision skill's cloud-tests reference, README and contracts (toolkit part); the private copies belong to the override and are done by the session that owns it
- [ ] 1.7 Override cloud-tests config piece: `excluded_paths` for the closed project (private, not in this repository)
## 2. Heavy-jobs fixes
- [x] 2.1 cgroup properties for detached jobs from config (`cgroup` key of the heavy-job piece: `cpu_weight`, `memory_high`, `io_weight`, null disables each, never MemoryMax) with tests of the systemd-run argv (`CgroupLimitsTest`)
- [x] 2.2 cloud-tests: account_limit outside the ledger lock, `now` after the lock, transcript scan with its own single-flight cache, with tests (`TestLimitOutsideTheLock`, 6 tests: the lock is free while `account_limit` runs for status, poll and wait; the scan runs once for concurrent waiters)
- [x] 2.3 Low findings: the gate false positives (heredoc in `<(...)`, `--dry-run` release script, `unittest` in series) already classify as light in this classifier and are now pinned by `FalsePositiveTest`; enqueue ENOENT retries the rename (`EnqueueRaceTest`); a nested `run`/`hold` inside a slot of the same pool runs in that slot instead of queueing (`NestedRunTest`, 5 tests)
- [x] 2.4 Hook coverage (D-01): `heavy-job-gate` also runs for the Monitor tool and `mcp__*__run_in_terminal` (matcher `Bash|Monitor|mcp__.*__run_in_terminal` in `hooks.heavy-jobs.json`), reads `tool_input.command` of each, ignores other tools and unknown shapes (`ShellToolsTest`, 4 tests, and 3 contract probes)
- [x] 2.5 A job's processes that do not inherit its environment are found too (Playwright's browsers drop `HEAVY_JOB_ID`): the `run` wrapper is the child subreaper of its command and collects the orphans it adopts by pid; `processes_of_job` adds the live descendants of the marked processes and of the wrapper and, for `--detach`, the processes in the unit's cgroup; `scan` folds the unmarked descendants of an orphan into its group and its `kill`. Tests in `test_heavy_job_orphans.py` (a grandchild started with `env -i` whose parent dies is stopped and the exit code kept; the unmarked child of a live marked server is stopped; `scan` lists both pids; the unit match), failing on the previous version; checked once by hand under real systemd
- [x] 2.6 Load tests never on the work machine: rule line in `trabajos-pesados` (PR 107) and the CI-only workflow `Self-test under load` with `scripts/stress-selftest.sh`, which refuses to run outside CI (PR 106; first run 6 of 6 green next to 4 busy loops)
## 3. Portability
- [ ] 3.1 Settings base layer for non-hook keys, merged only where absent
- [ ] 3.2 `install.sh services` for units and links, with generators for the routines, remote-control and supervisor-watchdog units, and a warning when the DDEV name guard is missing
- [ ] 3.3 Host layer and a single primary machine for supervision, routines and deploys
- [ ] 3.4 `install.sh doctor` (runtime dependencies) and parity manifest; contract probes independent of the override
- [ ] 3.5 Bootstrap calls install.sh; override as a private git repository and backup sources; manifest of third-party pieces
## 4. Remaining audit
- [ ] 4.1 Supervision module audit and a propagation proof per active supervisor
- [ ] 4.2 Remaining hooks, usage-watch, routines, fallback audit
- [x] 4.3 usage-watch tick cost: one app record per session with only the read fields, cached by path, mtime and size; one `Data` per tick; an index for `idle-rewrite` (PR 107; 6-7 min of CPU per tick down to 20-26 s, 450 MB)
## 5. Close
- [ ] 5.1 PRs to develop with CI green; integration and install by the toolkit supervisor
- [ ] 5.2 Proof of reload in each active supervisor's transcript; paused projects named
- [ ] 5.3 Notes in the knowledge vault
