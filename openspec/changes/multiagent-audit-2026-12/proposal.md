## Why

A second deep audit of the multi-agent system found that the rule "every app is compiled in the cloud, never on the
developer's machine" is not enforced anywhere, that the low-priority change for heavy jobs does not protect the machine
from detached jobs, that a recorded cloud-tests risk (a lock convoy) was never fixed, and that a second machine cannot
be brought to the same state with one documented path.

Findings behind this change (file and line references are to the code before this change):

- **App builds are not enforced or supported.** `heavy-job-gate` and `heavy-job` only check that a heavy command is
  wrapped, so `heavy-job run --kind build -- ./gradlew :app:assembleRelease` was allowed. The cloud-tests brief tells
  the cloud session it only runs tests, results come back as JSON and TSV only (no artifact channel), and the recipe
  schema has no builds. No project declared a build.
- **The classifier only knows Gradle.** `expo run:android`, `react-native run-android`, `eas build --local`,
  `flutter build`, `xcodebuild`, `fastlane gym`, `cap run`, `cordova build` and the package scripts or make targets that
  call them were classified light and let through.
- **Detached jobs escape cgroup limits.** `nice` does not compete across cgroups and `ionice` was a no-op on the
  audited machine (no I/O controller), so a `--detach` job (a systemd unit) kept `cpu.weight=100` and no memory cap
  next to a session scope with half of that.
- **cloud-tests lock convoy.** `cmd_wait` and `cmd_status` took `now` before the ledger lock and ran `settle()` inside
  it; `settle` reaches the account's usage limit, and when the usage endpoint says "no limit" (the normal case) it
  scanned every transcript line of the window while holding the lock.
- **Portability.** Only the `hooks` key of `settings.json` reaches a new machine, nothing prevents two machines from
  doing the same unattended work, there is no single bootstrap and no parity manifest.

## What Changes

1. **App builds are cloud-only.** A new classifier kind `app-build` (Gradle `assemble*`/`bundle*`/`install*`,
   `expo run:*`, `react-native run-*`, `eas build --local`, `flutter build|run`, `xcodebuild`, `fastlane gym|build_*`,
   `cap run|build`, `cordova build|run`, `ionic capacitor build|run`, and package scripts or make targets that call
   them, followed through the project's `package.json` and `Makefile`). Test tasks keep their kind; `expo prebuild`
   (sources, no binary) and `eas build` without `--local` (remote) are not app builds. `heavy-job-gate` denies an
   `app-build` even when wrapped in `heavy-job`, and `heavy-job run|hold` refuses it (exit 77), except in projects
   excluded from the cloud (cloud-tests config piece: `excluded_names`, `excluded_owners` and the new
   `excluded_paths`). The refusal says, for that project, how to get the build from the cloud, or to park the step and
   tell the project's supervisor when the project has no route yet.
2. **Cloud build channel: the project's GitHub Actions workflow.** Chosen over Claude cloud sessions because it is a
   proven round trip, the only route for iOS (macOS runners), it returns artifacts (`gh run download`) and it does not
   spend the Claude plan. `cloud-tests` gains a `builds` section in `.claude/cloud-tests.json` (`workflow`, `inputs`,
   `artifact`, `ref`, `timeout_min`) and `build <target>` / `build-wait <id>` / `build-fetch <id>` (dispatch, find the
   run, wait, download, sha256), all light. Builds are unsigned or debug in CI; signing stays local on the downloaded
   file. Moving a signing key to a third party, raising a billing limit or running more macOS minutes than the project
   already decided are hard limits for the developer. Superseded by `app-builds-claude-cloud`.
3. **Detached heavy jobs get cgroup limits.** `start_runner` passes `CPUWeight`, `MemoryHigh` (it throttles, never
   `MemoryMax`) and `IOWeight` from the `cgroup` key of the `heavy-job` config piece; per-machine values go in the
   override.
4. **cloud-tests lock convoy fixed**: `account_limit` is computed outside `with ledger(...)`, `now` is taken after the
   lock, and the transcript scan has its own single-flight cache.
5. **Low findings**: gate false positives (heredoc text inside `<(...)`, a release script run with `--dry-run`, `python
   -m unittest` counted as a runner by the series rule), the enqueue race (`ENOENT` on rename) and a nested
   `heavy-job run` inside a held slot.
6. **Portability** (second part, after the first ships): settings base layer for non-hook keys, `install.sh services`
   (units and links), `install.sh doctor` and a parity manifest, a per-host layer with one active "primary" machine
   (supervision, routines, deploys) at a time, a bootstrap that calls `install.sh`, the override as a private git
   repository, and a backup that carries the override, its secrets and the two state registries.

## Impact

- Toolkit: `global/scripts/lib/heavy_job_classifier.py`, `global/scripts/lib/app_build_policy.py` (new),
  `global/hooks/heavy-job-gate`, `global/scripts/heavy-job`, `global/scripts/cloud-tests`,
  `global/config/{heavy-job,cloud-tests}.json`, `global/rules/trabajos-pesados.md`, the supervision skill's reference
  about cloud tests, their tests and contracts.
- Override (private, not in this repository): the machine's copies of those rules and references, and the
  cloud-tests config piece's `excluded_paths` for a closed project that is not matched by name or owner.
- Projects (each by its own supervisor): add `builds` to the recipe and a workflow where missing, and replace every
  "build locally" text.
