# cloud-app-builds Specification

## Purpose

Defines how a project declares and requests app builds that run in the Claude cloud runner instead of on the developer's
machine: Android builds are cloud test suites that return their declared artifacts, and iOS builds, which need macOS,
use the project's manual GitHub Actions workflow only when a version is published. It exists because the earlier route
through GitHub Actions was ruled out for Android, so builds reuse the runner that already runs the tests.

## Requirements

### Requirement: Builds are declared as cloud suites with artifacts

The `builds` section of `.claude/cloud-tests.json` SHALL map each target name to an object. An `android` target points at one of the recipe's suites and lists the artifacts to bring back; an `ios` target names the project's manual GitHub Actions workflow. Each platform has its own keys and no others. An invalid section SHALL stop `build`, `build-wait` and `build-fetch` with exit 2 and a `BUILD_RECIPE_INVALID` line naming the target and the key.

#### Scenario: A good section is accepted and normalised

- **GIVEN** a recipe with suite `android-release` and target `android-release` with `platform: android`,
  `artifacts: ["out/*.aab"]` and no other key
- **WHEN** the recipe is validated
- **THEN** the target is `{suite, platform: android, artifacts, timeout_min: <the suite's>, max_mb: 300, allow_public: false}`

#### Scenario: A suite that does not exist is refused

- **GIVEN** a target whose `suite` is not a key of `suites`
- **WHEN** `cloud-tests build <target>` runs
- **THEN** it exits 2 and prints `BUILD_RECIPE_INVALID` naming the target and `suite`
- **AND** `claude` is not called and no ledger file is written

#### Scenario: Bad values are refused with the reason

- **GIVEN** targets with `artifacts: []`, `artifacts: ["/abs/app.apk"]`, `artifacts: ["../x"]`, `artifacts: ["-rf"]`,
  `timeout_min: 0`, `max_mb: "9"`, `platform: "web"`, an unknown key `bogus`, or a name `bad name`
- **WHEN** each recipe is validated
- **THEN** each is rejected with a message naming the offending key

#### Scenario: An iOS target takes the workflow keys

- **GIVEN** a target `{"platform": "ios", "workflow": "ios.yml", "inputs": {"configuration": "release", "e2e": true}, "ref": "release", "artifact": "app-ipa", "timeout_min": 45, "note": "by hand"}`
- **WHEN** the recipe is validated
- **THEN** it is accepted, with `inputs` values as strings (`"true"`), `timeout_min` 45 and no `suite` or `artifacts` needed
- **AND** an iOS target `{"platform": "ios", "note": "no route yet"}` with no `workflow` is also accepted

#### Scenario: A key of the other platform is refused

- **GIVEN** an iOS target with `suite` or `artifacts` or `max_mb` or `allow_public`, or a `workflow` file name that is not `*.yml` or `*.yaml`
- **WHEN** the recipe is validated
- **THEN** it is rejected with a message naming the offending key

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** The keys of an `android` target are `suite`, `platform`, `artifacts`, `timeout_min`, `max_mb`, `allow_public` and `note`; the keys of an `ios` target are `platform`, `workflow`, `inputs`, `ref`, `artifact`, `timeout_min` and `note`; a target name is letters, digits, `.`, `_`, `-`, starting with a letter or digit
- **AND** `platform` is `android` or `ios`; `suite` names a key of `suites`; `artifacts` is a list of 1 to 8 non-empty glob patterns that are relative, contain no `..` segment and do not start with `-`; `suite` and `artifacts` are required for `android`; `workflow` is optional for `ios` (a target without it has no route, see the iOS requirement)
- **AND** `timeout_min` is a whole number of 1 to 1440 and defaults to the suite's `timeout_min`, then to 60; `max_mb` is a whole number of 1 to 2000 and defaults to 300; `allow_public` is a boolean and defaults to false
- **AND** `note` is text and the program ignores it; a missing `builds` section means no targets

### Requirement: Android targets written for GitHub Actions are rejected clearly

A target that is not `platform: ios` and carries any of `workflow`, `inputs`, `ref` or `artifact` SHALL be rejected with
exit 2 and a `BUILD_RECIPE_INVALID` line saying that GitHub Actions is not used for Android or for tests and that the
target must point at a cloud suite with `suite` and `artifacts`. This check comes before the one that asks for `platform`,
so an old recipe written for the Actions design, which has no `platform`, gets this message.

#### Scenario: A legacy workflow target fails loudly

- **GIVEN** a recipe with `builds.app = {"workflow": "app.yml", "artifact": "app-apk"}` (the shape of the old design)
- **WHEN** `cloud-tests build app` runs
- **THEN** it exits 2 and the output contains `BUILD_RECIPE_INVALID`, `GitHub Actions is not used` and `suite`
- **AND** no `gh` and no `claude` command is run

#### Scenario: The same keys are the iOS keys

- **GIVEN** a recipe with `builds.ios = {"platform": "ios", "workflow": "ios.yml", "artifact": "app-ipa"}`
- **WHEN** the recipe is validated
- **THEN** it is accepted

### Requirement: build queues the target's suite through the cloud runner

`cloud-tests build <target> [--ref BRANCH]` SHALL read the recipe at the pushed commit of the branch and request the target's suite exactly as `cloud-tests request --suite` does, with the target's timeout, marking the ledger entry `kind: build`. It SHALL never start a process named `gh` and never open a cloud session other than the project's runner.

#### Scenario: A build is sent to an idle runner

- **GIVEN** a pushed branch, a valid Android target and a fake `claude` that accepts a launch
- **WHEN** `cloud-tests build android-release` runs
- **THEN** the first output line is `BUILD_RUN <run>` and the next starts with `SENT <run>`
- **AND** the request line passed to the fake `claude` is valid JSON that holds `run`, `sha`, `tree`, `suite`, `command`,
  `timeout_min`, `target`, `artifacts` and `max_mb`
- **AND** the ledger entry of `<run>` has `kind: build` and `state: sent`

#### Scenario: A busy runner queues the build

- **GIVEN** a run already sent to the current runner
- **WHEN** `cloud-tests build android-release` runs
- **THEN** it prints `BUILD_RUN <run>` and `QUEUED <run> position=1 …`, and exits 0
- **AND** the ledger entry has `state: queued`

#### Scenario: An unpushed commit is refused

- **GIVEN** a local commit that is not on `origin`
- **WHEN** `cloud-tests build android-release` runs
- **THEN** it exits 4 and prints `NOT_PUSHED`, and the ledger is unchanged

#### Scenario: A project without builds is told to park

- **GIVEN** a recipe without a `builds` section
- **WHEN** `cloud-tests build anything` runs
- **THEN** it exits 3, the output starts with `LOCAL` and tells the session to park the step and tell the project's
  supervisor, and no build is started anywhere

#### Scenario: An unknown target lists the declared ones

- **GIVEN** a recipe with targets `a` and `b`
- **WHEN** `cloud-tests build c` runs
- **THEN** it exits 3 and the output names `a` and `b`

#### Scenario: The suite's own preflight runs, the recipe's does not

- **GIVEN** a recipe with a top-level `preflight` that fails, and a build suite with no `preflight`
- **WHEN** `cloud-tests build <target>` runs with the checkout equal to the pushed commit
- **THEN** the top-level command is not run and the run is queued
- **AND** when the suite has its own failing `preflight`, the exit is 6 with `PREFLIGHT_FAILED` and nothing is queued

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the ledger entry carries the target, platform, artifact globs and `max_mb`, and the request line sent to the runner carries `target`, `artifacts` and `max_mb`
- **AND** the first output line is `BUILD_RUN <run>`, then the line `request` would print (`SENT`, `QUEUED`, `WAIT` or `REUSE`), then a line telling to wait with `build-wait <run>` in the background and fetch with `build-fetch <run>`
- **AND** the exit codes equal those of `request` for the same situations: 3 (`LOCAL`), 4 (`NOT_PUSHED`), 5 (`LAUNCH_FAILED`), 6 (`PREFLIGHT_FAILED`)

### Requirement: Build runs are deduplicated by target, and REUSE never offers a lost artifact

The ledger key of a build run SHALL combine the tree, the suite's command, the target name and the artifact globs, so a plain `request` of the same suite never satisfies a build. `REUSE` SHALL be offered only for a finished build whose artifact can still be obtained.

#### Scenario: A build in flight is waited for

- **GIVEN** a sent build run for tree T and target X
- **WHEN** `cloud-tests build X` runs again for tree T
- **THEN** the second `BUILD_RUN` is the same run id and the next line starts with `WAIT`

#### Scenario: A finished build whose branch was fetched and deleted

- **GIVEN** a done build run with `artifact_branch`, fetched earlier, the remote branch deleted, and its files still in
  the recorded directory with their sha256
- **WHEN** `cloud-tests build X` runs for the same tree
- **THEN** the output has `REUSE <run>` and `build-fetch <run>` then reports the files again without error

#### Scenario: A finished build whose branch and files are both gone

- **GIVEN** a done build run whose remote branch was deleted and whose recorded files no longer exist
- **WHEN** `cloud-tests build X` runs for the same tree
- **THEN** a new run is queued or sent and the output has no `REUSE`

#### Scenario: A test run does not satisfy a build

- **GIVEN** a done plain run of suite S for tree T with exit 0
- **WHEN** `cloud-tests build X` runs for tree T, X over suite S
- **THEN** a new build run is created

#### Scenario: A build does not supersede a test run

- **GIVEN** a queued plain run of suite S on branch B
- **WHEN** `cloud-tests build X` (suite S) runs on branch B for another tree
- **THEN** the queued plain run keeps its `queued` state

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** a request whose key matches a run in flight answers `WAIT`; two targets over one suite stay separate
- **AND** a finished run is reused only when it exited 0, delivered `artifact_branch`, and either that branch still exists on `origin` or the files of its recorded fetch are still on disk with matching sha256; otherwise it is ignored and a new run is queued
- **AND** a newer queued build supersedes an older queued build of the same target and branch, and never a queued run of any other kind

### Requirement: build-wait reports the outcome of a build run

`cloud-tests build-wait <run> [--timeout-min N]` SHALL dispatch on the format of the run id: a ledger id (`YYYYMMDD-HHMMSS-<4 hex>`) is an Android build and is polled in the ledger as `wait` does, following a superseded run to its successor, until the run is settled; a GitHub run id (digits only) is an iOS build and is followed through `gh` (see the iOS requirement); anything else exits 2 with `BUILD_USAGE`.

#### Scenario: An id of neither format is refused

- **WHEN** `cloud-tests build-wait run-7` runs, or with `20261202-101500` or `not-a-run`
- **THEN** it exits 2 and prints `BUILD_USAGE`, and neither `claude` nor `gh` runs

#### Scenario: A numeric id is an iOS run

- **GIVEN** an iOS build dispatched earlier, whose GitHub run id is `902` and whose record names `platform: ios`
- **WHEN** `cloud-tests build-wait 902` and `cloud-tests build-fetch 902` run
- **THEN** they follow the run with `gh run view` and `gh run download` as the iOS requirement says, and read no ledger run

#### Scenario: A delivered build

- **GIVEN** a done run with exit 0, `artifact_branch` and two files
- **WHEN** `cloud-tests build-wait <run>` runs
- **THEN** it exits 0 and prints `BUILD_DONE <run> 2 file(s)`

#### Scenario: A red build

- **GIVEN** a done run with exit 1 and a summary
- **WHEN** `cloud-tests build-wait <run>` runs
- **THEN** it exits 1 and prints `BUILD_FAILED <run> exit=1` and the summary

#### Scenario: A build that ran but did not deliver

- **GIVEN** a done run with exit 96 and `artifacts_error`
- **WHEN** `cloud-tests build-wait <run>` runs
- **THEN** it exits 8 and prints `BUILD_NO_ARTIFACT <run>` with the error

#### Scenario: A done run without the branch field

- **GIVEN** a done run with exit 0 and no `artifact_branch`
- **WHEN** `cloud-tests build-wait <run>` runs
- **THEN** it exits 8

#### Scenario: An expired run

- **GIVEN** a run that expired
- **WHEN** `cloud-tests build-wait <run>` runs
- **THEN** it exits 5 and prints `BUILD_EXPIRED <run>`

#### Scenario: The timeout

- **GIVEN** a run still sent and `--timeout-min 0`
- **WHEN** `cloud-tests build-wait <run> --timeout-min 0` runs
- **THEN** it exits 75 and prints `BUILD_TIMEOUT`

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** exit 0 and `BUILD_DONE <run> <n> file(s) …` when the run is done with exit 0 and an `artifact_branch`
- **AND** exit 1 and `BUILD_FAILED <run> exit=<n> <summary>` when it is done with another exit
- **AND** exit 8 and `BUILD_NO_ARTIFACT <run> <reason>` when it is done with exit 0 but without `artifact_branch`, or with exit 96
- **AND** exit 5 and `BUILD_EXPIRED <run>` when it expired or its tree mismatched; exit 3 when the run is unknown
- **AND** exit 75 and `BUILD_TIMEOUT` when `--timeout-min` elapsed first; without it, it waits until the ledger settles the run

### Requirement: iOS builds use the project's manual GitHub Actions workflow, only when publishing

An iOS target with a `workflow` SHALL be built by the project's GitHub Actions workflow on macOS, dispatched with `gh`. Before that, `build` SHALL read the workflow file at the commit it builds and refuse with exit 2 and `BUILD_WORKFLOW_NOT_MANUAL` unless its `on:` is `workflow_dispatch` alone. An iOS target with no `workflow` SHALL answer `BUILD_NO_ROUTE ios` (exit 7). The route SHALL NOT use the ledger or the runner and SHALL NOT sign anything.

#### Scenario: A manual workflow is dispatched

- **GIVEN** a pushed commit whose `.github/workflows/ios.yml` has `on: workflow_dispatch` (or `on:` with only a `workflow_dispatch:` key, or `on: [workflow_dispatch]`) and a fake `gh`
- **WHEN** `cloud-tests build ios` runs
- **THEN** `gh workflow run ios.yml --ref <ref> -f <k>=<v> …` is called once, the run that appears is found, and the output starts with `BUILD_RUN <github run id>`
- **AND** the output says an iOS build is launched by hand and only when a version is being published
- **AND** no ledger file exists and `claude` was not called

#### Scenario: A workflow with any other trigger is refused

- **GIVEN** workflows whose `on:` is `push`, `[push, workflow_dispatch]`, a block with `workflow_dispatch:` and `pull_request:`, `schedule`, `workflow_call`, or cannot be read
- **WHEN** `cloud-tests build ios` runs for each
- **THEN** each exits 2, prints `BUILD_WORKFLOW_NOT_MANUAL` naming the file and the offending trigger, and says an iOS build is launched by hand and only when a version is being published
- **AND** `gh` was not called

#### Scenario: The workflow is read at the pushed commit

- **GIVEN** a pushed commit whose workflow is manual-only and a working tree whose copy of it has a `push` trigger
- **WHEN** `cloud-tests build ios` runs
- **THEN** it dispatches, and the opposite case (manual in the working tree, `push` in the pushed commit) is refused

#### Scenario: An iOS target without a workflow has no route

- **GIVEN** a recipe with `builds.ios = {"platform": "ios", "note": "no route yet"}`
- **WHEN** `cloud-tests build ios` runs
- **THEN** it exits 7 and the output starts with `BUILD_NO_ROUTE ios`
- **AND** the fake `claude` was not called, no ledger file exists and no `gh` command ran

#### Scenario: The unpushed commit and the dispatch failures

- **GIVEN** an iOS target with a manual workflow
- **WHEN** the commit is not on `origin`, or `gh workflow run` fails, or no new run appears within the wait
- **THEN** the exit is 4 `NOT_PUSHED`, 5 `BUILD_DISPATCH_FAILED` with gh's reason, or 5 `BUILD_RUN_NOT_FOUND`

#### Scenario: Wait and fetch follow the GitHub run

- **GIVEN** an iOS run `902` dispatched by `build`
- **WHEN** `cloud-tests build-wait 902` and `cloud-tests build-fetch 902` run
- **THEN** wait polls `gh run view 902 --json status,conclusion,url` and ends with exit 0 `BUILD_DONE 902 success <url>`, 1 `BUILD_FAILED 902 <conclusion> <url>` or `BUILD_UNKNOWN` after repeated failures, or 75 `BUILD_TIMEOUT`
- **AND** fetch runs `gh run download 902 -n <artifact> -D <dir>`, prints `<sha256>  <size>  <path>` per file and `BUILD_FETCHED 902 <n> file(s) in <dir>`, or exits 1 with `BUILD_FETCH_FAILED` or `BUILD_NO_FILES`

#### Scenario: Android never reaches gh

- **GIVEN** an Android target and a fake `gh` that exits 99 and records its call
- **WHEN** `build`, `build-wait` and `build-fetch` run for it
- **THEN** the record file does not exist

#### Scenario: The route is one function

- **WHEN** the source of `cloud-tests` is read
- **THEN** `build_route('android')` is the cloud-session route, `build_route('ios')` is the Actions route, and the text `DECISION-PENDING` does not occur

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the workflow file is read from the commit of the ref being built (`git show <sha>:.github/workflows/<workflow>`), and the triggers are the first-level keys of `on:` whatever its form (a scalar, a flow list or map, a block of keys or items, the key quoted or not, comments and trailing comments ignored, children such as `inputs:` not counted); a missing file, or an `on:` that cannot be read, is refused with the same `BUILD_WORKFLOW_NOT_MANUAL`
- **AND** the recipe's `ref` and the `--ref` option choose the branch to dispatch; the ref must be a local branch whose commit is on `origin`, otherwise `NOT_PUSHED` (exit 4)
- **AND** the ids are told apart by format and the platform is recorded for the run (a record file under the state directory, with `platform: ios`)
- **AND** the output and the texts that mention this route say it is launched only when a version is being published, never as a routine check, and that signing needs Apple certificates stored as secrets of the project's Actions, which only the developer creates

### Requirement: A public repository needs an explicit opt-in

Before queuing an Android build, `cloud-tests build` SHALL decide whether the repository is public and SHALL refuse it with exit 3 and `BUILD_PUBLIC_REPO` unless the target has `allow_public: true`, because the artifact branch would be readable by anyone. The iOS route has no artifact branch and is not subject to this guard.

#### Scenario: A public repository is refused by default

- **GIVEN** an anonymous probe that succeeds and a target without `allow_public`
- **WHEN** `cloud-tests build X` runs
- **THEN** it exits 3, prints `BUILD_PUBLIC_REPO` and `allow_public`, and queues nothing

#### Scenario: The opt-in lets a public repository build

- **GIVEN** an anonymous probe that succeeds and a target with `allow_public: true`
- **WHEN** `cloud-tests build X` runs
- **THEN** the run is queued or sent

#### Scenario: A private repository is not asked for the opt-in

- **GIVEN** an anonymous probe that fails
- **WHEN** `cloud-tests build X` runs
- **THEN** the run is queued or sent

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the probe is an anonymous `git ls-remote https://github.com/<owner>/<name>.git` with the global and system git configuration ignored, no credential helper, prompts off and a 20 second limit; success means public
- **AND** a repository that cannot be read anonymously is treated as not public
- **AND** the probe URL is replaceable by an environment variable for tests

### Requirement: Excluded projects and fallback mode keep their behavior

`cloud-tests build` SHALL answer `LOCAL excluded project …` with exit 3 for a project the `cloud-tests` config piece
excludes, and `LOCAL fallback mode` with exit 3 while machine-wide fallback mode is active, in both cases before reading
the recipe. Neither case SHALL start a local build.

#### Scenario: An excluded project

- **GIVEN** the project's name is in `excluded_names`
- **WHEN** `cloud-tests build X` runs
- **THEN** it exits 3 with `LOCAL` and `excluded`, and nothing is queued

#### Scenario: Fallback mode

- **GIVEN** fresh machine-wide fallback state
- **WHEN** `cloud-tests build X` runs
- **THEN** it exits 3 with `LOCAL fallback mode`

### Requirement: The GitHub CLI and GitHub Actions are used only for iOS

No code path for an Android target or a ledger run id SHALL run `gh`, call a GitHub REST endpoint, dispatch a workflow or download an Actions artifact. The GitHub CLI SHALL be called only by the iOS route, and its helpers SHALL live in one marked section. The runner brief, the kit and the contract probes SHALL contain no instruction to use a workflow.

#### Scenario: A failing fake gh is never called by Android

- **GIVEN** an executable `gh` first on `PATH` that records its call and exits 99
- **WHEN** `build` (to `SENT`), `build-wait` (to `BUILD_DONE`) and `build-fetch` (to `BUILD_FETCHED`) run for one Android build
- **THEN** the record file does not exist

#### Scenario: The brief and the policy do not mention workflows for Android

- **WHEN** `cloud-tests brief` is printed
- **THEN** it contains neither `workflow` nor `GitHub Actions`, case-insensitively
- **AND** `global/scripts/lib/app_build_policy.py` mentions a workflow or GitHub Actions only in text about iOS

#### Scenario: Actions is confined to the iOS section

- **WHEN** `global/scripts/cloud-tests` is searched for `gh(`, `gh_bin`, `workflow_dispatch` and `gh run`
- **THEN** every match is inside the section whose banner says it is the iOS route

### Requirement: A refused local app build points to the right build route

`app_build_policy.refusal(cwd, why)` SHALL be the single source of the text shown by the gate and by `heavy-job run|hold` (exit 77). For an Android command it SHALL describe the Claude cloud runner route and no workflow; for an iOS command it SHALL describe the project's manual workflow, saying it is launched by hand and only when a version is being published. Exit code 77 and the exclusion rules SHALL not change.

#### Scenario: Android project, heavy-job refuses

- **GIVEN** a project with an Android target `android-release` and the command `./gradlew :app:assembleRelease`
- **WHEN** `heavy-job run -- ./gradlew :app:assembleRelease` runs
- **THEN** it exits 77 and its text contains `cloud-tests build`, `android-release`, `build-wait` and `build-fetch`
- **AND** it contains neither `workflow` nor `GitHub Actions`

#### Scenario: The gate shows the same text

- **GIVEN** the same project
- **WHEN** the heavy-job gate evaluates a Bash call `./gradlew :app:assembleRelease`
- **THEN** it denies it with the same refusal text as `app_build_policy.refusal`

#### Scenario: No builds declared

- **GIVEN** a project whose recipe has no `builds`
- **WHEN** the refusal is produced
- **THEN** it says the project declares no cloud build and tells the session to park the step and tell the supervisor

#### Scenario: An iOS command in a project with an iOS target that has a workflow

- **GIVEN** the refused command is `xcodebuild -scheme App` and the project has an iOS target `ios` with a `workflow`
- **WHEN** the refusal is produced
- **THEN** it names `cloud-tests build ios`, says the workflow runs on GitHub on a macOS runner, by hand and only when a version is being published, never as a routine check, and mentions `build-wait` and `build-fetch`
- **AND** it says signing needs Apple certificates stored as secrets of the project's Actions, which only the developer creates

#### Scenario: An iOS command in a project without an iOS workflow

- **GIVEN** the refused command is `xcodebuild -scheme App` and the recipe has no iOS target with a `workflow`
- **WHEN** the refusal is produced
- **THEN** it says the project declares no iOS workflow, the step is parked and the project's supervisor is told, and does not offer `cloud-tests build`

#### Scenario: An excluded project may still build locally

- **GIVEN** a project excluded in the `cloud-tests` config piece
- **WHEN** `heavy-job run -- ./gradlew :app:assembleRelease` runs
- **THEN** it is not refused with exit 77

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** for a project with Android targets: the targets, `cloud-tests build <target>`, `build-wait <run>` in the background, `build-fetch <run>`, and that signing is done locally on the fetched file
- **AND** for a project without a `builds` section: it declares none yet, the step is parked and the project's supervisor is told
- **AND** when `why` names an iOS tool: the iOS text of the scenarios above, chosen by whether the recipe has an iOS target with a `workflow`
- **AND** the iOS text is the only text of the policy that names a workflow or GitHub Actions

### Requirement: Shipped texts describe both routes and send load tests only to cloud-tests

The shipped rule, module note, docstrings and supervisor references SHALL describe Android builds as run by the Claude cloud runner and iOS builds as the project's manual Actions workflow, by hand and only when publishing. They SHALL mention `GitHub Actions`, `workflow_dispatch` or `un workflow` only in a sentence about iOS, and SHALL send load tests to `cloud-tests` without naming the project's CI.

#### Scenario: A text check finds Actions only in the iOS passages

- **WHEN** the listed shipped files are searched, case-insensitively, for `github actions`, `workflow_dispatch` and `un
  workflow`
- **THEN** every match is in a sentence that also contains `iOS`, outside the quoted history of `cambios.md`
- **AND** `CI del proyecto` has no match

#### Scenario: The load-test sentence

- **WHEN** the bullet that starts with the load-test rule of `trabajos-pesados.md` is read
- **THEN** it contains `cloud-tests` and `heavy-job` and contains neither `CI` nor `workflow`

#### Scenario: The rule keeps its enforcement facts

- **WHEN** the first bullet of `trabajos-pesados.md` is read
- **THEN** it still states exit 77, the excluded projects, local signing, and parking when `builds` is missing, and it
  names `cloud-tests build`, `build-wait` and `build-fetch`
- **AND** it says the iOS build is the project's manual Actions workflow, launched by hand and only when publishing, and that Apple signing credentials are the developer's to create

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the files covered are `global/rules/trabajos-pesados.md`, `global/modules/heavy-jobs.yaml`, the docstrings of `global/scripts/cloud-tests` and `global/scripts/heavy-job`, `global/skills/supervisa-sesiones/reference/piezas-opcionales.md` and the current entry of `global/skills/supervisa-sesiones/reference/cambios.md`
- **AND** the load-test sentence of `trabajos-pesados.md` sends load tests to `cloud-tests` and does not mention the project's CI or a workflow
- **AND** `cambios.md` gains a new dated entry and the earlier 2026-12-02 entry is not rewritten
- **AND** `scripts/cloud/README.md` documents the artifact return channel next to the Android preset and the iOS route
- **AND** no shipped file names the developer or the date of his order
