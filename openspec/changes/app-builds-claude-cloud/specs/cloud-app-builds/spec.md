## ADDED Requirements

### Requirement: Builds are declared as cloud suites with artifacts

The `builds` section of `.claude/cloud-tests.json` SHALL map each target name to an object that points at one of the recipe's suites and lists the artifacts to bring back, with no other keys than the ones below. An invalid section SHALL stop `build`, `build-wait` and `build-fetch` with exit 2 and a `BUILD_RECIPE_INVALID` line naming the target and the key.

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

#### Scenario: An iOS placeholder needs neither suite nor artifacts

- **GIVEN** a target `{"platform": "ios", "note": "no route yet"}`
- **WHEN** the recipe is validated
- **THEN** it is accepted

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** The only keys are `suite`, `platform`, `artifacts`, `timeout_min`, `max_mb`, `allow_public` and `note`; a target name is letters, digits, `.`, `_`, `-`, starting with a letter or digit
- **AND** `platform` is `android` or `ios`; `suite` names a key of `suites`; `artifacts` is a list of 1 to 8 non-empty glob patterns that are relative, contain no `..` segment and do not start with `-`; `suite` and `artifacts` are required unless `platform` is `ios`
- **AND** `timeout_min` is a whole number of 1 to 1440 and defaults to the suite's `timeout_min`, then to 60; `max_mb` is a whole number of 1 to 2000 and defaults to 300; `allow_public` is a boolean and defaults to false
- **AND** `note` is text and the program ignores it; a missing `builds` section means no targets

### Requirement: Targets written for GitHub Actions are rejected clearly

A target that carries any of `workflow`, `inputs`, `ref` or `artifact` SHALL be rejected with exit 2 and a
`BUILD_RECIPE_INVALID` line saying that GitHub Actions is not used and that the target must point at a cloud suite with
`suite` and `artifacts`.

#### Scenario: A legacy workflow target fails loudly

- **GIVEN** a recipe with `builds.app = {"workflow": "app.yml", "artifact": "app-apk"}`
- **WHEN** `cloud-tests build app` runs
- **THEN** it exits 2 and the output contains `BUILD_RECIPE_INVALID`, `GitHub Actions is not used` and `suite`
- **AND** no `gh` and no `claude` command is run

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

`cloud-tests build-wait <run> [--timeout-min N]` SHALL accept only a run id of the ledger's format (`YYYYMMDD-HHMMSS-<4 hex>`), otherwise exit 2 with `BUILD_USAGE`, and SHALL poll the ledger as `wait` does, following a superseded run to its successor, until the run is settled.

#### Scenario: A numeric GitHub run id is refused

- **WHEN** `cloud-tests build-wait 12345` runs
- **THEN** it exits 2 and prints `BUILD_USAGE`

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

### Requirement: iOS has no build route and says so without falling back

A target with `platform: ios` SHALL make `cloud-tests build <target>` print `BUILD_NO_ROUTE ios` and exit 7, before reading the ledger, checking the pushed commit or calling `claude`, and SHALL never fall back to a local build or to GitHub Actions.

#### Scenario: An iOS target is parked

- **GIVEN** a recipe with `builds.ios = {"platform": "ios"}`
- **WHEN** `cloud-tests build ios` runs
- **THEN** it exits 7 and the output starts with `BUILD_NO_ROUTE ios`
- **AND** the fake `claude` was not called, no ledger file exists and no `gh` command ran

#### Scenario: The placeholder is visible in the code

- **WHEN** the source of `cloud-tests` is searched for `DECISION-PENDING(ios)`
- **THEN** it occurs exactly once, in the route function

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the one-line reason says the developer has not chosen an iOS route, the step is parked and nothing is built locally or in GitHub Actions
- **AND** a single function decides the route of a platform: the cloud-session route for `android`, no route for `ios`, with a comment `DECISION-PENDING(ios)` marking where the pending decision plugs in

### Requirement: A public repository needs an explicit opt-in

Before queuing a build, `cloud-tests build` SHALL decide whether the repository is public and SHALL refuse it with exit 3 and `BUILD_PUBLIC_REPO` unless the target has `allow_public: true`, because the artifact branch would be readable by anyone.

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

### Requirement: The GitHub CLI and GitHub Actions are not part of the build path

No code path of `build`, `build-wait` or `build-fetch` SHALL run `gh`, call a GitHub REST endpoint, dispatch a workflow or
download an Actions artifact. The runner brief, the kit, `app_build_policy.py`, the contract probes and the module notes
SHALL contain no instruction to use a workflow. The old `gh` helpers and their environment overrides SHALL be removed.

#### Scenario: A failing fake gh is never called

- **GIVEN** an executable `gh` first on `PATH` that records its call and exits 99
- **WHEN** `build` (to `SENT`), `build-wait` (to `BUILD_DONE`) and `build-fetch` (to `BUILD_FETCHED`) run for one build
- **THEN** the record file does not exist

#### Scenario: The brief and the policy do not mention workflows

- **WHEN** `cloud-tests brief` is printed and `global/scripts/lib/app_build_policy.py` is read
- **THEN** neither contains `workflow` or `GitHub Actions`, case-insensitively

#### Scenario: The removed helpers are gone

- **WHEN** `global/scripts/cloud-tests` is searched for `CLOUD_TESTS_GH`, `gh_bin`, `workflow_dispatch` and `gh run`
- **THEN** there is no match

### Requirement: A refused local app build points to the cloud runner

`app_build_policy.refusal(cwd, why)` SHALL be the single source of the text shown by the gate and by `heavy-job run|hold` (exit 77) and SHALL describe the Claude cloud runner route, never a workflow or GitHub Actions. Exit code 77 and the exclusion rules SHALL not change.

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

#### Scenario: An iOS command

- **GIVEN** the refused command is `xcodebuild -scheme App`
- **WHEN** the refusal is produced
- **THEN** it says iOS has no build route yet and the step is parked, and does not offer `cloud-tests build`

#### Scenario: An excluded project may still build locally

- **GIVEN** a project excluded in the `cloud-tests` config piece
- **WHEN** `heavy-job run -- ./gradlew :app:assembleRelease` runs
- **THEN** it is not refused with exit 77

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** for a project with Android targets: the targets, `cloud-tests build <target>`, `build-wait <run>` in the background, `build-fetch <run>`, and that signing is done locally on the fetched file
- **AND** for a project without a `builds` section: it declares none yet, the step is parked and the project's supervisor is told
- **AND** when `why` names an iOS tool: iOS has no route yet and the step is parked

### Requirement: Shipped texts describe the cloud-session route and never send builds or load tests to Actions

The shipped rule, module note, docstrings and supervisor references SHALL describe app builds as run by the project's Claude cloud runner (`cloud-tests build`, `build-wait`, `build-fetch`, signing local, iOS parked) and SHALL NOT contain `GitHub Actions`, `workflow_dispatch` or the phrase `un workflow` in a build or load-test context.

#### Scenario: A text check finds no Actions

- **WHEN** the listed shipped files are searched, case-insensitively, for `github actions`, `workflow_dispatch`, `un
  workflow` and `CI del proyecto`
- **THEN** there is no match outside the quoted history of `cambios.md`

#### Scenario: The load-test sentence

- **WHEN** the bullet that starts with the load-test rule of `trabajos-pesados.md` is read
- **THEN** it contains `cloud-tests` and `heavy-job` and contains neither `CI` nor `workflow`

#### Scenario: The rule keeps its enforcement facts

- **WHEN** the first bullet of `trabajos-pesados.md` is read
- **THEN** it still states exit 77, the excluded projects, local signing, and parking when `builds` is missing, and it
  names `cloud-tests build`, `build-wait` and `build-fetch`

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the files covered are `global/rules/trabajos-pesados.md`, `global/modules/heavy-jobs.yaml`, the docstrings of `global/scripts/cloud-tests` and `global/scripts/heavy-job`, `global/skills/supervisa-sesiones/reference/piezas-opcionales.md` and the current entry of `global/skills/supervisa-sesiones/reference/cambios.md`
- **AND** the load-test sentence of `trabajos-pesados.md` sends load tests to `cloud-tests` and does not mention the project's CI or a workflow
- **AND** `cambios.md` gains a new dated entry and the earlier 2026-12-02 entry is not rewritten
- **AND** `scripts/cloud/README.md` documents the artifact return channel next to the Android preset
