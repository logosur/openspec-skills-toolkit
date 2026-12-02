# Tasks — app-builds-claude-cloud

Rules for every task: nothing here compiles an app or runs a whole suite on the developer's machine. Module-level test
runs below are single files (light). The one real build is task 8.4, in a cloud session. Run a module with
`python3 -m unittest scripts.toolkit.tests.pieces.<module>[.<Class>]`. Tests never contact GitHub: a fake `claude`, a local
bare repository as `origin`, throwaway directories, and, in the Android build tests, a fake `gh` that fails if it is ever run
(the iOS tests use a working fake `gh`). GitHub Actions is used only by the iOS route (design D9, D13).

## 0. Before starting

- [x] 0.1 Rebase or merge the branch of the change that adds the toolkit's own cloud suites (it edits
  `.claude/cloud-tests.json` and may edit the load-test sentence of `global/rules/trabajos-pesados.md`) if it has been
  merged; otherwise apply tasks 7.1 and 8.1 on top of whatever is there and make the edit idempotent (skip the sentence if it
  already names `cloud-tests` only).
  Check: `git log origin/develop --oneline -3` read; `git diff --stat origin/develop` lists only this change's files.
- [x] 0.2 Read, do not change, the list of what `gh` is used for: `grep -n "gh(\|gh_bin\|CLOUD_TESTS_GH" global/scripts/cloud-tests`.
  Check: every hit is inside the "app builds" section; if any is outside it, stop and record it in `design.md` before
  continuing. These helpers are not deleted: they stay as the iOS route (task 3.4).

## 1. Tests first (they must fail on the old code)

- [x] 1.1 Rewrite `TestBuilds` in `scripts/toolkit/tests/pieces/test_cloud_tests.py` for the new recipe and commands
  (replace `FAKE_GH` by a fake `gh` that records its call in a file and exits 99; replace the Actions scenarios by the
  Android scenarios of `cloud-app-builds`: recipe validation (good, missing suite, each bad value, the iOS keys and the
  iOS target without a workflow, a key of the other platform), legacy `workflow` key on a target without `platform`, `build` to `SENT` and `QUEUED`, `NOT_PUSHED`, no builds, unknown target, suite-only preflight,
  deduplication (`WAIT`, `REUSE` with the branch or the local files, no `REUSE` when both are gone, test run does not satisfy
  a build, build does not supersede a test run), `build-wait` (every outcome and exit code, ids of neither format), the iOS target without a workflow (exit 7), public repository
  (probe URL replaced by an env variable pointing to a local bare repository or to a missing path), excluded and
  fallback, the no-`gh` guarantee for Android).
  Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_cloud_tests.TestBuilds` fails, with assertion errors and
  no import or setup error.
- [x] 1.2 Add `TestBuildFetch` and `TestBuildPrune` in the same file for the `cloud-build-artifacts` scenarios of fetch,
  verification, deletion, foreign branches, `--keep-branch`, pruning and `status`. Each test builds the artifact branch with
  the kit's own publish function against a local bare `origin`, then edits one thing (manifest field, a part byte, the
  tip) to make the failing case.
  Check: the new classes fail (assertion errors) on the old code.
- [x] 1.3 Add kit tests to `scripts/toolkit/tests/pieces/test_cloud_tests_kit.py` for packing (parts, hashes, red build,
  no match, name clash, size cap, symlink escape), publishing (real push to a local bare repository, assistant identity,
  rejected push with three attempts, exit 96 result) with `PART_BYTES` lowered.
  Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_cloud_tests_kit` fails only in the new tests.
- [x] 1.4 Add policy and text tests: in a new `scripts/toolkit/tests/pieces/test_app_build_refusal.py` the refusal
  text for an Android project, a project with no builds, an iOS tool with an iOS workflow declared and an iOS tool without
  one, from `heavy-job` and from the gate (the existing `test_heavy_job_app_build.py` only covers the classifier table); a
  second new small test module `scripts/toolkit/tests/pieces/test_no_actions_in_builds.py` that searches the listed shipped files for
  `github actions`, `workflow_dispatch` and `un workflow` (each match must sit in a sentence that also contains `iOS`; for
  `cambios.md` only the new entry is checked) and for `CI del proyecto` (no match), and checks the first bullet and the load-test bullet of the rule.
  Check: both fail on the old texts.
- [x] 1.5 Add `TestIosBuilds` in the same file for the iOS route, with the working fake `gh` of the old tests: dispatch of a
  manual workflow (`on: workflow_dispatch`, a block with only that key, a flow list of one), refusal of every other trigger
  and of an unreadable `on:` or a missing file (exit 2, `BUILD_WORKFLOW_NOT_MANUAL`, `gh` not called), the workflow read at
  the pushed commit and not in the working tree, `--ref` and the recipe's `ref`, run lookup (old runs and other events are
  not taken for the new one), `BUILD_DISPATCH_FAILED`, `BUILD_RUN_NOT_FOUND`, `NOT_PUSHED`, excluded and fallback, no
  ledger and no `claude`, `build-wait` on a numeric id (success, failure, timeout 75, repeated `gh` failures), `build-fetch`
  (named artifact, `--dir`, failure, empty, record or `--target`), the `BUILD_RUN` output saying by hand and only when
  publishing, no ledger file and no slot taken, and that the Android route never reaches this code.
  The tests give the manual workflow shapes real projects use: a `workflow_dispatch:` block with nested `inputs:` three levels
  deep, a trailing comment, a quoted `"on":` key, comments and blank lines inside the block.
  Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_cloud_tests.TestIosBuilds` fails (assertion errors, no setup
  error) on the old code, which has no manual-only check.

## 2. Kit: pack and publish

- [x] 2.1 `cloud_tests_kit.py`: add `PART_BYTES`, `pack_artifacts(req, cwd, out)` (globs, safe files, sort, name clash, size
  cap before reading, parts, manifest) returning the manifest or raising a one-line error.
  Check: the packing tests of 1.3 pass.
- [x] 2.2 `cloud_tests_kit.py`: add `publish_artifacts(req, out, cwd)` (identity check, scratch repository, one orphan
  commit, three push attempts to `refs/heads/cloud-artifacts/<run>`, scratch directory removed) and wire both into
  `cmd_run` after a green command and before `result.json`; add `artifact_branch`, `artifacts_commit`, `artifacts`,
  `artifacts_error`, and exit 96 on any failure.
  Check: all of `test_cloud_tests_kit` passes.
- [x] 2.3 `cloud-tests`: `BRIEF_VERSION = 4`; add 96 to `RETRYABLE_EXITS`; extend the brief (fields to copy, leave the
  artifact branch alone, single pushed branch); `request_line` carries `target`, `artifacts`, `max_mb` for build entries.
  Check: the brief tests (fields present, no `workflow`, version 4, retired version 3 runner) pass.

## 3. cloud-tests: recipe, request, build

- [x] 3.1 Replace `validate_builds` and `BUILD_KEYS` with the schema of `cloud-app-builds`: the Android keys (suite,
  platform, artifacts, timeout_min, max_mb, allow_public, note) and the iOS keys (platform, workflow, inputs, ref, artifact,
  timeout_min, note), the legacy-key message for a non-iOS target, an iOS target without `workflow` accepted. Read the
  recipe at the pushed commit (`load_recipe`), not from the working tree.
  Check: the recipe tests of `TestBuilds` pass.
- [x] 3.2 Factor the body of `cmd_request` into a function both `request` and `build` call (resolve ref, eligibility,
  find existing, preflight, supersede, enqueue, dispatch, pump, stop redundant), taking the optional build fields; the
  build key, the REUSE rule (branch exists or recorded files verify), supersede limited to the same kind and target, and
  the suite-only preflight live in that function.
  Check: the whole of `TestRequest*` classes of the module still pass (no behavior change for tests) and the dedupe tests
  of `TestBuilds` pass.
- [x] 3.3 `cmd_build`: print `BUILD_RUN <run>` then the request lines then the wait/fetch hint; exit codes 3, 4, 5, 6;
  call the prune step first (task 4.3) and the public-repository check (5.2) before queuing.
  Check: the `build` tests of `TestBuilds` pass.
- [x] 3.4 Keep `gh_bin`, `gh`, `GH_*`, `BUILD_ID_RE` (numeric), `build_record_path` and the dispatch and run lookup, but only
  as the iOS route: one section whose banner says so, reached through `build_route('ios')`; add the ledger-format id check
  and the dispatch on the id's format. Add the manual-only check of the workflow file (design D13).
  Check: every match of `grep -nE "gh\(|gh_bin|CLOUD_TESTS_GH|workflow_dispatch|gh run" global/scripts/cloud-tests` is inside
  that section, and `grep -c DECISION-PENDING global/scripts/cloud-tests` prints 0.

## 4. cloud-tests: build-wait, build-fetch, prune

- [x] 4.1 `cmd_build_wait` over the ledger for a ledger id (follows supersede, exits 0, 1, 5, 8, 75, 3, 2 as specified), and
  over `gh` for a numeric id (the iOS route).
  Check: the `build-wait` tests of `TestBuilds` and `TestIosBuilds` pass.
- [x] 4.2 `cmd_build_fetch`: scratch bare repository, single-ref fetch, extraction, manifest and tip checks, join and
  verify, move, ledger record, hash lines, `BUILD_FETCHED`, delete the branch unless `--keep-branch`, idempotent second
  call, `BUILD_BRANCH_GONE`, `BUILD_VERIFY_FAILED`, `BUILD_NOT_READY`, `BUILD_NO_ARTIFACT`, scratch cleanup on every path;
  a numeric id goes to the iOS download.
  Check: `TestBuildFetch` passes, and the fetch tests of `TestIosBuilds`.
- [x] 4.3 Pruning: `prune_artifact_branches(proj, data)` (runs of this ledger only, older than `BUILD_BRANCH_TTL_S`, never
  fetched, plain `git push origin --delete`), called by `build`; `status` lists unfetched artifact branches with age.
  Check: `TestBuildPrune` passes, including the foreign-branch test.

## 5. iOS, public repositories, modes

- [x] 5.1 `build_route(platform)` returns `cloud-session` for `android` and `actions` for `ios`; `cmd_build` branches on it
  after resolving the pushed commit and reading the recipe there. The iOS branch reads `.github/workflows/<workflow>` at the
  commit of the ref, extracts the triggers of `on:` and refuses unless
  they are exactly `workflow_dispatch` (`BUILD_WORKFLOW_NOT_MANUAL`, exit 2), then dispatches with `gh`; a target without
  `workflow` answers `BUILD_NO_ROUTE ios` (exit 7); neither route touches the other's state.
  Check: `TestIosBuilds` passes and the iOS tests of `TestBuilds` pass; `grep -c "DECISION-PENDING" global/scripts/cloud-tests`
  prints 0.
- [x] 5.2 `repo_is_public(proj)` (anonymous `ls-remote`, global and system git config ignored, no credential helper, no
  prompt, 20 s; the URL replaceable by `CLOUD_TESTS_PUBLIC_PROBE_URL` for tests); `BUILD_PUBLIC_REPO` (exit 3) without
  `allow_public`, for an Android target only.
  Check: the three public-repository tests pass.
- [x] 5.3 `main`: fallback mode answers `LOCAL fallback mode` for `build` too; the excluded-project check stays first.
  Check: the excluded and fallback tests pass.
- [x] 5.4 Update the self-test (`cloud-tests self-test`) with one build round trip against its fake `claude` and local
  origin: build to `SENT`, simulated result with the artifact branch made by the kit, `build-wait`, `build-fetch`.
  Check: `python3 global/scripts/cloud-tests self-test` exits 0 (offline: fake `claude`, local origin; it needs `script(1)`)
  and `python3 -m unittest scripts.toolkit.tests.pieces.test_cloud_tests.TestSelfTest` passes.

## 6. Policy text and contract

- [x] 6.1 `app_build_policy.py`: new `refusal` texts (Android targets, no builds, an iOS tool with and without an iOS
  workflow declared), `builds_of` returns the platform and whether an iOS target has a `workflow`; the Android texts do not
  mention a workflow or Actions, the iOS text says by hand, only when publishing, and who creates the signing credentials;
  docstring updated.
  Check: the refusal tests of 1.4 pass for `heavy-job` and for the gate; `heavy-job-gate` tests still pass
  (`python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_gate`).
- [x] 6.2 `global/contracts/cloud-tests.yaml`: probes for `build` of a missing recipe (exit 3, `LOCAL`), `build-wait
  not-a-run` (exit 2, `BUILD_USAGE`, kept), `build-fetch not-a-run` (exit 2), the help text listing `build-fetch`,
  `BUILD_NO_ROUTE` and `BUILD_WORKFLOW_NOT_MANUAL`.
  Check: `python3 scripts/validate-toolkit.py` exits 0 and each new probe's `args` run by hand against
  `global/scripts/cloud-tests` give the exit code and text the probe declares.

## 7. Texts of this repository

- [x] 7.1 `global/rules/trabajos-pesados.md`: first bullet describes the Claude cloud runner for Android (`cloud-tests build`,
  `build-wait <run>`, `build-fetch <run>`, unsigned or debug builds, signing local, no `builds` means park and tell the
  supervisor, exit 77, exclusions) and, in its own sentence, iOS: the project's manual Actions workflow on macOS, launched by
  hand and only when publishing a version, the only use of Actions that remains, signing credentials created by the
  developer; the load-test bullet sends load tests to `cloud-tests` (a suite the project
  declares) and never to a CI workflow or `heavy-job`.
  Check: `test_no_actions_in_builds` passes for this file.
- [x] 7.2 Docstrings: the "App builds are not test suites" paragraph and the `build` lines of `cloud-tests --help`
  (recipe keys for both platforms, artifact branch, new exit codes, `BUILD_NO_ROUTE`, `BUILD_WORKFLOW_NOT_MANUAL`); the
  `app-build` kind line of `heavy-job` if it names the route.
  Check: `python3 global/scripts/cloud-tests --help` mentions Actions only in lines about iOS (`| grep -i actions | grep -vci
  ios` prints 0) and `| grep -c BUILD_NO_ROUTE` prints at least 1.
- [x] 7.3 `global/modules/heavy-jobs.yaml` note on apps (Claude cloud runner and artifact branch for Android, the manual iOS
  workflow, `gh` needed only for iOS).
  Check: `validate-toolkit.py` exits 0; `test_no_actions_in_builds` passes for the file.
- [x] 7.4 `global/skills/supervisa-sesiones/reference/piezas-opcionales.md` (row and paragraph) and a new dated entry at
  the top of `reference/cambios.md` (what the supervisor does when it reloads: read the new bullet, rewrite Android recipes
  that carry `workflow`, point targets at suites, keep an iOS workflow manual-only). The 2026-12-02 entry that describes Actions is left untouched.
  Check: `test_no_actions_in_builds` passes for the two files; `git diff` of `cambios.md` only adds lines.
- [x] 7.5 `scripts/cloud/README.md`: a section "Getting a build back" with the artifact branch, the 40 MiB parts, `max_mb`,
  the verification and deletion, the public-repository opt-in and the domains an Android build needs, plus a short "iOS"
  paragraph (manual workflow on macOS, by hand and only when publishing, signing credentials are the developer's).
  `README.md` of the repository: rewrite any build mention that sends Android builds to Actions.
  Check: every sentence of those two files that mentions GitHub Actions for builds is about iOS.
- [x] 7.6 Add one line to `openspec/changes/multiagent-audit-2026-12/proposal.md` under its §2: "Superseded by
  `app-builds-claude-cloud`" and tick nothing there.
  Check: `openspec validate multiagent-audit-2026-12` gives the same verdict as before the edit.

## 8. This repository's own build target and the real build

- [x] 8.1 `scripts/cloud/android-probe.sh`: when `ANDROID_PROBE_OUT` is set and an `.aab` exists, copy it there; print its
  path in the summary. Nothing else changes (exit 0 whatever it finds).
  Check: `bash -n scripts/cloud/android-probe.sh`; a small shell test in a temp folder with a fake bundle path (the probe's
  tail is wrapped in a function that the test sources) shows the copy happens only with the variable.
- [x] 8.2 `.claude/cloud-tests.json`: suite `android-build-probe` (`ANDROID_PROBE_OUT=build-out bash
  scripts/cloud/android-probe.sh`, `timeout_min` 75) and target `android-probe` (`platform: android`, `suite`, `artifacts:
  ["build-out/*.aab"]`, `timeout_min` 75, `allow_public: true`, a `note` that it builds a throwaway app).
  Check: the recipe validates in the unit test of 1.1 (invalid-recipe rejection is tested there, against a local bare
  origin, because the recipe is read at the pushed commit and a local edit is never read). Locally, only the push guard is
  probed: with the commit unpushed, `python3 global/scripts/cloud-tests build android-probe` answers `NOT_PUSHED` (exit 4).
  Note for the implementer: today `cmd_build` checks the target against the working-tree recipe (exit 3) before the push
  check; with the pushed-commit rule the push check comes first, then recipe validity, then the target lookup.
- [x] 8.3 Gates before the real build: `openspec validate app-builds-claude-cloud --strict`; `python3 -m unittest
  scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py`; the module runs of tasks 1 to 6, each as its own command (never several test files in one command, which would count as a
  suite);
  `python3 scripts/privacy-check.py --staged --require-private`. The toolkit's complete test suite is not run on this
  machine: it runs as the `full` cloud suite when the change that declares it has landed
  (`cloud-tests request --suite full --ref <branch>`, cite `cloud-tests result <run>`); until then the single-module runs
  above are the evidence and the report says the full suite did not run.
- [x] 8.4 `[prod-verify]` Real Android build in a cloud session, from the pushed branch: `cloud-tests build android-probe`
  (expect `SENT` or `QUEUED`; the first request after the brief change launches a fresh runner), `cloud-tests build-wait
  <run>` in the background, `cloud-tests build-fetch <run>`. Then, on the laptop and light: `sha256sum` of the file against
  the manifest, `ls -l`, `unzip -l <aab> | grep -o 'base/lib/[^/]*' | sort -u`, `git ls-remote origin
  'refs/heads/cloud-artifacts/*'` (the run's branch is gone). Record in `design.md`: the bundle size, the ABIs, the run's
  duration, the push duration if the runner reports it, the repository size before and after if readable, and any cloud
  proxy limit met. If the push is rejected for size, record the largest size that passed and lower the default of
  `max_mb`. If the build fails for network reasons, record the blocked hosts from the probe's summary and stop: the
  environment's allowed domains are the developer's to change.
  Check: `BUILD_DONE` and `BUILD_FETCHED` printed, sha256 equal, at least 30 MB, four ABIs listed, branch deleted.
- [x] 8.5 Contention measurement (HYPOTHESIS of D5): during 8.4, request one short test suite behind the build and record how
  long it waited (`cloud-tests status`). Record the number in `design.md`.

## 9. Not in this repository: the global configuration session

This repository does not carry the machine's private copies of rules, rule details or skill references. The global
configuration session of the machine does the following after this change is installed, and records it in the vault:

- [x] 9.1 Update the same two passages in the private override's copy of the rule `trabajos-pesados` (the first bullet about
  app builds and the load-test sentence): the cloud runner route for Android instead of Actions; iOS through the project's
  manual Actions workflow, launched by hand and only when publishing a version (the one use of Actions that remains), its
  Apple signing credentials created by the developer; and load tests to `cloud-tests`, never to a project CI workflow. Run `./install.sh drift` and expect the rule `in-sync` (no `override-base-changed`).
  Evidence (2026-12-02): the private copy of the rule was updated and installed; `./install.sh drift` reports every installed
  file in sync (`drift: in-sync 409`, no `override-base-changed`), and the live rule mentions GitHub Actions only for the
  manual iOS workflow.
- [x] 9.2 Update the machine's private detail file for that rule and the private supervisor reference on cloud tests
  (the section "Builds de apps"): the same two routes (Android in the cloud runner with the artifact branch, iOS in the manual
  Actions workflow), the exit codes, and that the earlier text sending Android builds to Actions is replaced. Neither file is part of this repository.
  Evidence (2026-12-02): both files now describe the Android cloud-runner route (artifact branch, sha256 check, branch deleted
  after the fetch), the manual iOS workflow (`workflow_dispatch` only) and the exit codes of `build`, `build-wait` and
  `build-fetch`, and each mentions Actions only for iOS. `./install.sh doctor`: 56 checks, 0 FAIL; `supervisor-lock skill-lint`: ok.
- [x] 9.3 Reload the supervisor skills (the global session's `[recarga de skill]` message) so each supervisor reads the new
  entry of `cambios.md`, and tell the supervisors of the paused projects that their Android build workflows and `builds`
  recipes are to be rewritten when they resume, and that an iOS workflow stays but must be manual-only (`workflow_dispatch`
  and no other trigger).
  Evidence (2026-12-02): done through the reload mechanism instead of a separate message. Installing the new `cambios.md` entry
  changed the supervisor skill's content digest, so every live supervisor got `SKILL_CHANGED` and confirmed the reload (each active
  supervisor lock records the new skill timestamp). Paused projects are told when they resume: `project-pause resume` lists every
  `cambios.md` entry dated after the supervisor last read the skill, and this entry tells them to rewrite Android build workflows
  and `builds` recipes and to keep any iOS workflow manual-only.

## 10. Closing

- [x] 10.1 `openspec validate app-builds-claude-cloud --strict` exits 0.
- [x] 10.2 `python3 scripts/privacy-check.py --staged --require-private` and `--message <file>` exit 0.
- [x] 10.3 One commit per task group, English messages, the configured identity, no hook skipped; push the branch; open no
  pull request from this change's authoring session.
