# Design — app-builds-claude-cloud

Labels: **FACT** (read in code or docs, or measured and written down by a project), **INFERENCE** (follows from facts),
**HYPOTHESIS** (to be measured), **UNKNOWN**.

## Context

- **FACT.** Today `cloud-tests build|build-wait|build-fetch` (`global/scripts/cloud-tests`, "app builds" section) call
  `gh workflow run`, `gh run list`, `gh run view` and `gh run download`; the recipe's `builds.<target>` is
  `{workflow, ref, inputs, artifact, timeout_min, note}`. The brief and the module notes say the cloud session "only runs
  tests". The module `heavy-jobs` lists `python3` and `git` as its binaries, not `gh`.
- **FACT.** The test path is a Claude Code cloud session per project (the runner): created with `claude --cloud` under
  `script(1)`, fed one request at a time with `claude -p <line> --cloud <session>`, result returned as `runs/<run>.json`
  on the branch `cloud-tests-results`. The ledger (`~/.claude/state/cloud-tests/<project key>.json`) dedupes by
  `run_key(tree, command)`, queues, holds during the account's usage limit, expires silent runners, supersedes queued runs
  of the same suite and branch.
- **FACT.** The runner kit (`global/scripts/lib/cloud_tests_kit.py`) is embedded verbatim in the brief and runs the
  command in one process. `BRIEF_VERSION` is 3. A runner launched with another brief version or another `kit_sha` is not
  given new runs (`runner_usable`), and `sweep` retires it.
- **FACT.** A cloud session builds Android. `scripts/cloud/README.md` records (2026-11-24/25, Ubuntu 24.04, 4 CPUs, 15 GB,
  no KVM): a 43 MB bundle with four ABIs, 344 s of Gradle with a warm cache (407 s in all), 739–1755 s cold; the SDK comes
  from a Docker Hub image in about 107 s; the environment's allowed domains need Google's Maven, the React Native Maven
  host and JitPack. `cloud-tests status` for this repository lists the probe runs behind those numbers.
- **FACT (measured by a consumer project on 2026-12-02, written in that project's release documentation).** From a cloud
  session: creating a GitHub release fails with HTTP 403 "not permitted for this session type"; a branch can be pushed but
  not deleted; an Android APK of 98.5 MB was pushed as an orphan commit with three parts of 40 MiB and a manifest with
  its sha256, and the branch exists on the remote with those blobs. GitHub rejects single files over 100 MB.
- **FACT.** The developer's decision (notes of the developer, summarised): no GitHub Actions for tests or Android
  builds; Android builds go to a Claude cloud session. For iOS he chose the option "Actions only for iOS": keep GitHub
  Actions for the iPhone workflow only, launched by hand and only when a version is being published. A cloud session has
  no macOS, so this is the one route that can build iOS.
- **INFERENCE.** Because pushing a branch is the one write the cloud session is allowed and already proven for a 98 MB
  file, the existing return channel (git) is also the artifact channel.

## Decisions

### D1 — Return channel: one ephemeral orphan branch per build

The kit pushes `cloud-artifacts/<run>` (the ledger run id, so the laptop never searches for it): one orphan commit holding
`manifest.json` and the parts. The result JSON on `cloud-tests-results` carries `artifact_branch`. `build-fetch` fetches
that single ref into a scratch bare repository (the project's repository is untouched), joins and verifies, writes the
files, then deletes the remote branch.

Options weighed:

| Option | Verdict | Why |
|---|---|---|
| Ephemeral branch (chosen) | works | **FACT**: pushing is allowed and a 98 MB file already crossed it; no new credential; works for private repositories because it uses the credentials the runner already pushes the results with; reversible (a rebuild recreates it). Costs: a deleted branch's objects stay on GitHub until it collects them (UNKNOWN how long, and whether it counts against a private repository's storage); a public repository exposes the branch while it exists (D9). |
| GitHub release asset | rejected | **FACT**: HTTP 403 "not permitted for this session type" from a cloud session. It would also create tags and, in a public repository, a public download. |
| The results branch | rejected | Every build would stay in its history for good, and published history is not rewritten here. |
| Git LFS | rejected | Needs repository and account setup, bandwidth and storage quotas. UNKNOWN how a cloud session's git proxy treats LFS. |
| Object storage, a registry, a paste service | rejected | A new credential or account in a third party: a hard limit for the developer, and a cloud session cannot be given secrets. |
| GitHub Actions artifacts | excluded by order for Android | The developer ruled Actions out for tests and Android builds. They remain the iOS route (D9). |
| One huge commit on the results branch with a pruning job | rejected | Pruning would rewrite published history. |

Why delete after fetching and not keep: a build is 40–100 MB or more; a repository would grow by that for every build.
The laptop deletes (the cloud cannot), never with force, only the branch named after a run of this project's ledger, and
only after the sha256 of every file matched. `--keep-branch` skips the deletion. A branch nobody fetched is pruned by the
next `build` of that project after three days (D8).

### D2 — Builds ride the suite machinery

`build` is `request` for the suite the target names, with extra fields on the ledger entry (`kind: build`, `target`,
`artifacts`, `max_mb`). It therefore inherits: eligibility, the pushed-commit check (`NOT_PUSHED`, 4), `LOCAL` (3),
`LAUNCH_FAILED` (5), usage-limit hold (`held_by_limit_until`), the queue and `QUEUE_MAX_S`, the runner's deadline and
replacement, `pump`, `sweep`, `poll` and `status`. `build-wait` is the same polling as `wait`, with build-specific
output and exit codes. Nothing in the build path starts another kind of cloud session, so the rule "nobody opens a cloud
session by hand" still holds.

The recipe is read at the pushed commit (`git show <sha>:.claude/cloud-tests.json`), as `request` does, not from the
working tree, so the run builds exactly the code and recipe that was pushed.

*Alternative rejected:* a second runner for builds. It would avoid one build blocking test suites, but doubles the
sessions, the ledger and the sweep rules. See the contention hypothesis below.

### D3 — Recipe: `builds.<target>`

```json
"builds": {
  "android-release": {
    "suite": "android-release",
    "platform": "android",
    "artifacts": ["android/app/build/outputs/bundle/release/*.aab"],
    "timeout_min": 75,
    "max_mb": 300,
    "allow_public": false,
    "note": "free text for people"
  },
  "ios": {
    "platform": "ios",
    "workflow": "ios.yml",
    "inputs": {"configuration": "release"},
    "ref": "release",
    "artifact": "app-ipa",
    "timeout_min": 60,
    "note": "launched by hand, only when publishing a version"
  }
}
```

The keys depend on the platform. An `android` target takes `suite`, `platform`, `artifacts`, `timeout_min`, `max_mb`,
`allow_public`, `note`. An `ios` target takes `platform`, `workflow`, `inputs`, `ref`, `artifact`, `timeout_min`, `note`
(the shared optional keys are `timeout_min` and `note`). A key of the other platform is rejected naming the key. An `ios`
target without `workflow` is accepted (it is the old placeholder shape) and `build` answers `BUILD_NO_ROUTE ios` for it, so
a recipe that only reserved the name keeps working. `workflow` is a file name `*.yml` or `*.yaml` under
`.github/workflows/`.

- `suite` (required unless `platform` is `ios`): a key of `suites`, whose `command` builds. The command may be anything that
  leaves the files in the checkout (a Gradle call, a project script). `artifacts` (required unless iOS): 1 to 8 glob
  patterns relative to the checkout root, no absolute path, no `..`, no leading `-`. `platform`: `android` or `ios`.
- `timeout_min` defaults to the suite's, then 60. `max_mb` defaults to 300 (a design choice: 3× the largest measured
  artifact; UNKNOWN what the cloud git proxy accepts above 98 MB, so the first real build above that size reports it).
- `workflow`, `inputs`, `ref`, `artifact` are the keys of the Actions design. On an `android` target they are rejected by
  name with a message that GitHub Actions is not used for Android and what to write instead (exit 2), so a recipe prepared
  on an old branch fails loudly. They are the iOS keys.
- A suite requested directly with `request --suite` still just runs its command and returns no artifacts.

### D4 — The kit packs and publishes; the brief only reports

*Why the kit and not prose in the brief:* the packing, hashing, splitting, size check and push are deterministic code that
can be tested offline against a local bare repository. The brief is prose a model follows; the existing publication step
of the result already is the weakest link and is kept as it is.

After the command exits 0, and only if the request carries `artifacts`, the kit (before it writes `result.json`):

1. expands the globs inside the checkout (regular files only, symlinks followed only if they stay inside, sorted,
   deduplicated); no match is an error; two files with the same basename are an error; the total size above `max_mb` is an
   error (checked before reading the files);
2. writes `/tmp/<run>.artifacts/`: for each file `<name>.part.NN` (40 MiB parts, two digits, `split`-compatible names) and
   `manifest.json`: `{version, run, target, commit, tree, files: [{name, path, bytes, sha256, parts}]}`;
3. checks that `git var GIT_AUTHOR_IDENT` in the scratch repository is not the assistant's identity (same rule as the
   results commit); otherwise an error and no push;
4. `git init`, one commit, `git push origin HEAD:refs/heads/cloud-artifacts/<run>` to the checkout's `origin`, up to three
   attempts; never deletes anything and never pushes any other ref;
5. adds to `result.json`: `artifact_branch`, `artifacts_commit` (the pushed commit), `artifacts` (`name`, `bytes`,
   `sha256` per file). On any error it adds `artifacts_error` (one line) and sets `exit` to **96**.

Exit 96 means "the build ran but its files did not arrive". It is in `RETRYABLE_EXITS` next to 97 and 98, so a failed
delivery is never reused and the next `build` runs again. An exit other than 0 from the command skips the packing, so a
red build uploads nothing.

### D5 — Brief version 4

The brief gains: the artifact fields to copy from `result.json` into the result JSON, and a sentence that the kit has
already pushed `cloud-artifacts/<run>` and the runner must not touch it or any branch other than `cloud-tests-results`.
The rule "never push to any branch" keeps its single exception for the results branch and names the artifact branch as the
kit's. `BRIEF_VERSION` becomes 4 and the kit digest changes: every live runner is retired at its next dispatch and a fresh
one is launched (a cold start of about 15 min budget, `LAUNCH_OVERHEAD_MIN`). The brief never mentions workflows.

**HYPOTHESIS (to measure).** One runner per project means a 7–30 minute build delays test suites queued behind it, while
keeping its warm Gradle cache (**FACT**: warm 344 s against cold 739–1755 s) for the next build. Measure the queue
age of test runs behind builds during the first week. If it hurts, a second runner kind is a separate change.

### D6 — `build-fetch`

1. Resolve the run in the ledger; refuse anything not done (`BUILD_NOT_READY`, 3) or without `artifact_branch`
   (`BUILD_NO_ARTIFACT`, 8).
2. If the files of an earlier fetch are still in the recorded directory with matching sha256 and `--dir` is not asked for
   elsewhere, report them again (`BUILD_FETCHED … already local`): fetching twice is safe even though the first fetch
   deleted the branch.
3. Otherwise `git init --bare` in a scratch directory, `git fetch <origin> refs/heads/cloud-artifacts/<run>`; a missing ref
   is `BUILD_BRANCH_GONE` (1): the artifact is gone, request a new build.
4. Check the fetched tip equals `artifacts_commit` when the result has it; read `manifest.json` and require `run`, `commit`
   and `tree` to equal the ledger entry's; join the parts into a temporary file next to the destination; require size and
   sha256 to equal the manifest *and* the result JSON's `artifacts`. Any mismatch is `BUILD_VERIFY_FAILED` (1): nothing is
   written to the destination and the branch stays (evidence).
5. Move the verified files into `.claude/context/cloud-builds/<run>/` of the working tree (or `--dir`), print one
   `<sha256>  <size>  <path>` line per file and `BUILD_FETCHED <run> <n> file(s) in <dir>: not signed for a store; sign
   locally if it is a release`. Record the directory and hashes in the ledger entry.
6. Delete the branch with `git push origin --delete cloud-artifacts/<run>` unless `--keep-branch`; a failure to delete is a
   warning, not a failure of the fetch.

Light: git and hashing only; no heavy-job slot.

### D7 — Dedupe, REUSE and supersede for builds

- The key is `run_key(tree, command + "\n#build " + target + " " + json(artifacts))`, so a plain test request of the same
  suite never satisfies a build and two targets over one suite stay apart.
- A finished build is REUSEd only while its artifacts can still be had: its branch exists on the remote
  (`git ls-remote`), or the files of a recorded fetch still verify. Otherwise the finished run is skipped and a new run is
  queued. A REUSE that could not be fetched would be a trap, so it is not offered.
- A queued build is superseded only by a newer queued build of the same target and branch, never by a test run of the same
  suite name.
- A build run uses only its own suite's `preflight`, not the recipe's top-level one (which checks test-suite style).

### D8 — Housekeeping of branches

`build` first prunes: for runs of this project's ledger whose `artifact_branch` is older than three days and was never
fetched, it deletes `cloud-artifacts/<run>` (same safeguards as D6). `status` prints a line per unfetched artifact branch
with its age. Nothing outside the ledger's run ids is ever deleted, so a branch a person or another project made under the
same prefix is left alone.

### D9 — iOS: the project's manual Actions workflow, and the public-repository guard

- **Route.** A single function, `build_route(platform)`, returns the route of a platform: `cloud-session` for `android`,
  `actions` for `ios`. The Android route is D2 to D8. The iOS route is the one the toolkit had before this change,
  restricted: `gh workflow run <workflow> --ref <ref> -f k=v …`, then `gh run list` to find the run that appeared,
  `build-wait` with `gh run view`, `build-fetch` with `gh run download`. It touches neither the ledger nor the runner,
  takes no heavy-job slot, and keeps its own record file (`builds/<run>.json` in the state directory, with
  `platform: ios`). Its run ids are GitHub's numbers; Android ids are the ledger's `YYYYMMDD-HHMMSS-xxxx`. The two formats
  never overlap, so `build-wait` and `build-fetch` dispatch on the id's format and use the platform recorded for the run
  (ledger entry or record file). A run id of neither format is `BUILD_USAGE` (exit 2). `build-fetch --target <name>` is
  kept for a numeric id whose record file is missing (another machine); it is rejected for a ledger id.
- **Manual only (D13).** Before dispatching, `build` reads the workflow file at the pushed commit and refuses unless its
  `on:` has `workflow_dispatch` and nothing else.
- **Only when publishing.** The refusal text of the gate and `heavy-job`, the rule and the READMEs say an iOS build is
  launched only when a version is being published, never as a routine check, because it spends GitHub's macOS minutes. This
  is a rule for sessions, written; the code can only make the workflow manual.
- **No workflow declared.** A `platform: ios` target without `workflow` answers `BUILD_NO_ROUTE ios` with exit 7, queues
  nothing and calls neither `gh` nor `claude`. The refusal of a local iOS tool says the same when the project declares no
  iOS workflow, and points at `cloud-tests build <target>` when it does.
- **Signing.** An iOS build is signed in the project's workflow with Apple certificates stored as secrets of the project's
  Actions. Creating or uploading those credentials is a hard limit of this machine: sessions never do it, the developer
  does. The toolkit ships no iOS workflow and signs nothing.
- **Public repository (Android only).** The artifact branch is readable by anyone while it exists. A repository is public
  when an anonymous `git ls-remote https://github.com/<owner>/<name>.git` succeeds (global and system git config ignored,
  no credential helper, 20 s). The authenticated `ls-remote` of the pushed-commit check has just succeeded, so an anonymous
  failure means "not publicly readable" and there is no unknown state. A public repository needs `"allow_public": true`
  on the target; without it `build` answers `BUILD_PUBLIC_REPO` (exit 3) and queues nothing. The iOS route has no artifact
  branch, so the guard does not apply to it.

### D10 — Migration of existing projects

- Recipes written for the Actions design (`workflow` key) fail validation with the message of D3. Their supervisors
  rewrite them when the projects are resumed: point `builds.<target>.suite` at a suite whose command is the project's
  build script, list the output files, delete the workflow.
- A project that already packs its own artifact branch (its script splits files and pushes a branch) can keep doing it
  until it moves to `artifacts`; the toolkit does not touch branches it did not create (D8). Its fetch script keeps
  working. When it moves, it deletes its own packing and fetch scripts.
- The Android preset `scripts/cloud/android-env.sh` stays a copy-into-the-project helper; the toolkit ships no Android
  recipe.

### D11 — Exit codes of the build commands

| Code | Output | Meaning |
|---|---|---|
| 0 | `BUILD_RUN`, `BUILD_DONE`, `BUILD_FETCHED` | success |
| 1 | `BUILD_FAILED`, `BUILD_VERIFY_FAILED`, `BUILD_BRANCH_GONE`, `BUILD_FETCH_FAILED`, `BUILD_NO_FILES`, `BUILD_UNKNOWN` | the build or the delivery failed (the last three are the iOS route) |
| 2 | `BUILD_USAGE`, `BUILD_RECIPE_INVALID`, `BUILD_WORKFLOW_NOT_MANUAL` | wrong argument or recipe (also the `workflow` key on an Android target), or an iOS workflow that has a trigger besides `workflow_dispatch` |
| 3 | `LOCAL …`, `BUILD_PUBLIC_REPO`, `BUILD_NOT_READY`, unknown run | not eligible, parked, or not finished |
| 4 | `NOT_PUSHED` | push the branch first |
| 5 | `LAUNCH_FAILED`, `BUILD_EXPIRED`, `BUILD_DISPATCH_FAILED`, `BUILD_RUN_NOT_FOUND` | no runner, the run expired or mismatched, or (iOS) the dispatch failed or its run never appeared |
| 6 | `PREFLIGHT_FAILED` | the suite's own check-only commands failed |
| 7 | `BUILD_NO_ROUTE` | an iOS target that declares no `workflow` |
| 8 | `BUILD_NO_ARTIFACT` | the run is done but delivered no branch (exit 96, `artifacts_error`, or a recipe without artifacts) |
| 75 | `BUILD_TIMEOUT` | `build-wait --timeout-min` elapsed |

Codes 3–6 are the ones `request` already uses.

### D12 — Tests never build

Every test uses a fake `claude`, a local bare repository as `origin`, and temporary directories. In the Android build
tests, a fake `gh` that exits 99 and records its call is on the `PATH`: the suite fails if it is ever called. The iOS tests
use a working fake `gh` (answers from files, as before this change) and fail if the real `gh` or the network is used. The kit's packing and
publishing run for real against small files and a local bare repository; the 40 MiB part size is a module constant the
tests lower. The one real build is the `[prod-verify]` task, in a cloud session.

## Risks and unknowns

- **UNKNOWN.** Whether GitHub keeps, counts or bills the unreachable objects of a deleted branch in a private repository,
  and for how long. Mitigation: one branch per build, deleted after use, pruned after three days; measure repository size
  before and after the real build.
- **UNKNOWN.** The largest push the cloud git proxy accepts (98.5 MB is the largest measured). `max_mb` defaults to 300
  and the real build reports it.
- **Risk.** An iOS workflow is the project's own file and may drift: the manual-only check reads it at every `build`, but
  nothing stops a project from adding a trigger later except that check. Its macOS minutes are paid on GitHub.
- **UNKNOWN.** Whether each consumer project's iOS workflow already exists and is manual-only. Their supervisors check it
  when they next build for publication; the toolkit refuses otherwise.
- **HYPOTHESIS.** Queue contention between builds and tests on one runner (D5).
- **HYPOTHESIS.** A cold runner's first Android build fits `timeout_min` 75: the measured cold Gradle time is 739–1755 s
  plus 107 s for the SDK, so there is margin, but it depends on the runs that hit HTTP 429 from Maven Central.
- **Risk.** The artifact of a public repository is exposed for the minutes the branch lives. Guarded by D9.
- **Risk.** Deleting a remote branch is the one destructive remote operation here. It is limited to the toolkit's own
  transient ref, follows a verified fetch, is never forced, and can be switched off per call.
- **Risk.** A change to the brief retires live runners: the next test run after installing pays a cold launch.

### D13 — The manual-only check of an iOS workflow

`build` for an iOS target reads `.github/workflows/<workflow>` at the commit that will be built (`git show <sha>:<path>`;
the ref is a local branch whose commit is on `origin`, so the commit is always in the local repository) and extracts the triggers of the top-level `on:` key
without a YAML library (the scripts are standard-library only): a scalar (`on: workflow_dispatch`), a flow list or map
(`on: [push, workflow_dispatch]`), or a block of keys or `- items`. The key may be quoted. The set of trigger names must be
exactly `{workflow_dispatch}`. Anything else (push, pull_request, schedule, `workflow_call`, `release`, or an `on:` it
cannot read) makes `build` print `BUILD_WORKFLOW_NOT_MANUAL <file>: <what was found>` with the fix and exit 2, before
`gh` is called. A missing file at that commit, an unreadable `on:` and a wrong trigger are the same single refusal. Only
the first-level keys under `on:` count as triggers (the children of `workflow_dispatch:`, such as `inputs:` and their
`type:`, do not), comments and blank lines are ignored, and a trailing comment after a value is stripped. Reading is
conservative: when the parser is unsure it refuses. It is a guard against a routine trigger, not a YAML validator.

## Implementation notes (deviations and limits found while building it)

- **Which refusal text an iOS tool gets.** The classifier's reason (`why`) is the only thing `refusal` receives, and it
  does not carry a platform field. `app_build_policy.is_ios` reads it: an Apple tool (`xcodebuild`, `run:ios`,
  `run-ios`, `fastlane gym`, TestFlight) or the word `ios` without `android` is iOS; anything ambiguous (`flutter build`,
  `expo run`) is told the Android route. A project with only an iOS workflow that runs an ambiguous command is told to
  park the step. A hypothesis, not a measurement: no consumer project was checked.
- **`--help` carries the build codes.** The module docstring is not part of `--help` (only its first line is), so the
  build lines and exit codes live in an epilog (`HELP_BUILDS`) that the confinement test also reads.
- **Reuse of a finished build.** A finished build is reused when its recorded files still verify on disk or when its
  artifacts branch is still on origin; it is requested again only when both are gone.
- **Contract probes.** The new probes of `global/contracts/cloud-tests.yaml` were run by hand against
  `global/scripts/cloud-tests` (`build` outside a repository: exit 3 `LOCAL`; `build-fetch not-a-run`: exit 2
  `BUILD_USAGE`; the help names `BUILD_NO_ROUTE` and `BUILD_WORKFLOW_NOT_MANUAL`) and checked by
  `validate-toolkit.py`; `toolkit verify` was not run on an installed target.
- **The probe script is sourceable.** `scripts/cloud/android-probe.sh` returns early when sourced so a shell test can call
  `copy_bundle` without measuring anything. While writing that test, the first run sourced the unguarded script and
  started the probe's network and template steps on this machine; it was stopped within two minutes (no SDK pull, no
  Gradle) and left `/tmp/android-probe` behind, which this session could not delete.
- **Real cloud build (8.4), measured 2026-12-02 from this branch's own script** (`python3 global/scripts/cloud-tests
  --repo "$PWD" build android-probe`, never the installed one), commit `ec4c74a`, run `20261202-210233-212e`:
  - Request at 21:02:31 answered `QUEUED position=1` (not `SENT`): the runner of the old brief was busy with another
    branch's full-suite run, so the build was dispatched at 21:11:12, the moment that run finished, to a runner launched
    then with the new brief. `build-wait` ran in the background and printed `BUILD_DONE` at 21:39:52 (exit 0).
  - Runner-side `duration_s` 1600 (26.7 min): SDK and JDK `prepare` 113 s (image pull 82 s, copy 29 s), template app 27 s,
    one Gradle attempt 1446 s with 359 tasks and 16 native ones, no HTTP 429, no host blocked (the probe's network list
    answered 200 for every build host). The artifact is `app-release.aab`, 45,209,471 bytes (43.1 MiB), pushed once
    with one attempt as `cloud-artifacts/20261202-210233-212e` (tip `47131455b7b9`).
  - `build-fetch` printed `BUILD_FETCHED` and the sha256 `0b8bbabcbbd135d7be3298227c7255032aa741e2362a613fc054a18bafd9a6a2`;
    `sha256sum` of the file on disk gives the same value and equals the result's `artifacts[0].sha256`; `ls -l` gives the
    same size; `unzip -l` lists `base/lib/` for `arm64-v8a`, `armeabi-v7a`, `x86` and `x86_64`. The branch was deleted
    by the fetch: `git ls-remote origin 'refs/heads/cloud-artifacts/*'` printed nothing afterwards, and a second
    `build-fetch` answered `(already local)` and `BUILD_FETCHED` again without touching origin.
  - Not measured: the duration of the push from the cloud (the runner does not report it) and the repository size before
    and after (not readable from here). No cloud proxy limit was met, so the default `max_mb` 300 stays: the largest
    size that passed is 43.1 MiB, well below it.
- **Queue contention (8.5), measured in the same window.** Another cloud run of the full suite
  (`20261202-205115-c7f9`, another branch) was dispatched at 20:51:14 and finished at 21:11:12 (1154 s). The build
  requested at 21:02:31 waited 8 min 41 s for it and then ran 28 min 31 s from dispatch to its result being read. A
  short suite (`network-probe`, `20261202-210241-3480`) requested behind the build at 21:02:39 was dispatched at 21:39:43
  and finished at 21:40:19, with a runner-side duration of 14 s: it waited 37 min 4 s to run 14 s. That confirms the
  hypothesis of D5 for one runner and one queue: a short suite behind a long build or suite waits for the whole of it.
  One sample, not a distribution.
- **Self-test failure message.** `TestSelfTest` keeps its assertions, but its message now leads with every self-test line
  that is not `ok`, then the tail, because a cloud run of the full suite showed `1 failure(s)` with the name of the
  failed check cut off. The failure is intermittent (it passes locally and in other cloud runs) and its cause is unknown
  until a run shows the line.
- **Not verified here.** The complete toolkit suite (it runs as a cloud suite, not on this machine), `toolkit verify` on
  an installed target and the global configuration of section 9.
