## 1. App builds cloud-only
- [x] 1.1 Classifier kind `app-build` with a table test (`test_heavy_job_app_build.py`: 43 forms that match, 40 that must not) of every form in proposal §1 and of the commands that must not match (`cat android/build.gradle`, `grep -r assembleRelease docs/`, `git log -- android/`, `./gradlew testDebugUnitTest`, `expo prebuild`, `eas build -p ios`, `gh workflow run`, `gh run download`)
- [ ] 1.2 Replay the new classifier over real recent Bash commands of every project's transcripts before installing; zero hits on reading commands (counts in the evidence below)
- [x] 1.3 heavy-job-gate denies `app-build` wrapped or not, except excluded projects; per-project deny text (route or park-and-tell); fails open on an internal error
- [x] 1.4 heavy-job run/hold/run --detach refuse `app-build` (exit 77) except excluded projects
- [x] 1.5 cloud-tests `builds` recipe section + `build`, `build-wait`, `build-fetch` with a fake `gh` in tests (dispatch, run lookup, failure, sha256): `TestBuilds`, 20 tests
- [ ] 1.6 Rules: toolkit `global/rules/trabajos-pesados.md`, the supervision skill's cloud-tests reference, README and contracts (toolkit part); the private copies belong to the override and are done by the session that owns it
- [ ] 1.7 Override cloud-tests config piece: `excluded_paths` for the closed project (private, not in this repository)
## 2. Heavy-jobs fixes
- [ ] 2.1 cgroup properties for detached jobs from config with tests of the systemd-run argv
- [ ] 2.2 cloud-tests: account_limit outside the ledger lock, `now` after the lock, transcript scan with its own cache, with a test
- [ ] 2.3 Low findings: gate false positives (heredoc in `<(...)`, `--dry-run` release script, `unittest` in series), enqueue ENOENT, nested run inside a held slot
## 3. Portability
- [ ] 3.1 Settings base layer for non-hook keys, merged only where absent
- [ ] 3.2 `install.sh services` for units and links, with generators for the routines, remote-control and supervisor-watchdog units, and a warning when the DDEV name guard is missing
- [ ] 3.3 Host layer and a single primary machine for supervision, routines and deploys
- [ ] 3.4 `install.sh doctor` (runtime dependencies) and parity manifest; contract probes independent of the override
- [ ] 3.5 Bootstrap calls install.sh; override as a private git repository and backup sources; manifest of third-party pieces
## 4. Remaining audit
- [ ] 4.1 Supervision module audit and a propagation proof per active supervisor
- [ ] 4.2 Remaining hooks, usage-watch, routines, fallback audit
## 5. Close
- [ ] 5.1 PRs to develop with CI green; integration and install by the toolkit supervisor
- [ ] 5.2 Proof of reload in each active supervisor's transcript; paused projects named
- [ ] 5.3 Notes in the knowledge vault
