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
- **FACT.** The developer's current decision (notes of the developer, summarised): no GitHub Actions for tests or
  builds; Android builds go to a Claude cloud session; iOS has no route without macOS and the decision is queued with
  "leave iOS unbuilt until the developer decides" as the default.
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
| GitHub Actions artifacts | excluded by order | The developer ruled Actions out. |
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
  "ios": {"platform": "ios", "note": "no route yet"}
}
```

- `suite` (required unless `platform` is `ios`): a key of `suites`, whose `command` builds. The command may be anything that
  leaves the files in the checkout (a Gradle call, a project script). `artifacts` (required unless iOS): 1 to 8 glob
  patterns relative to the checkout root, no absolute path, no `..`, no leading `-`. `platform`: `android` or `ios`.
- `timeout_min` defaults to the suite's, then 60. `max_mb` defaults to 300 (a design choice: 3× the largest measured
  artifact; UNKNOWN what the cloud git proxy accepts above 98 MB, so the first real build above that size reports it).
- `workflow`, `inputs`, `ref`, `artifact` are the keys of the Actions design. They are rejected by name with a message that
  GitHub Actions is not used and what to write instead (exit 2), so a recipe prepared on an old branch fails loudly.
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

### D9 — iOS and the public-repository guard

- **iOS.** `platform: ios` makes `build` print `BUILD_NO_ROUTE ios: …` and exit **7**, before reading the ledger or
  calling `claude`: no queue, no runner, no local build, no Actions. The text says the developer has not chosen a route
  and the step is parked. The code routes through one function, `build_route(platform)`, that returns the route for
  Android and `None` for iOS, with a comment `DECISION-PENDING(ios)` at the single place a decision plugs in. The refusal
  text of `heavy-job`/the gate says the same when the refused command is an iOS tool (`xcodebuild`, `fastlane gym`,
  `expo run:ios`, …).
- **Public repository.** The artifact branch is readable by anyone while it exists. A repository is public when an
  anonymous `git ls-remote https://github.com/<owner>/<name>.git` succeeds (global and system git config ignored, no
  credential helper, 20 s). The authenticated `ls-remote` of the pushed-commit check has just succeeded, so an anonymous
  failure means "not publicly readable" and there is no unknown state. A public repository needs `"allow_public": true`
  on the target; without it `build` answers `BUILD_PUBLIC_REPO` (exit 3) and queues nothing.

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
| 1 | `BUILD_FAILED`, `BUILD_VERIFY_FAILED`, `BUILD_BRANCH_GONE` | the build or the delivery failed |
| 2 | `BUILD_USAGE`, `BUILD_RECIPE_INVALID` | wrong argument or recipe (also the legacy `workflow` key) |
| 3 | `LOCAL …`, `BUILD_PUBLIC_REPO`, `BUILD_NOT_READY`, unknown run | not eligible, parked, or not finished |
| 4 | `NOT_PUSHED` | push the branch first |
| 5 | `LAUNCH_FAILED`, `BUILD_EXPIRED` | no runner, or the run expired or mismatched |
| 6 | `PREFLIGHT_FAILED` | the suite's own check-only commands failed |
| 7 | `BUILD_NO_ROUTE` | iOS (no route decided) |
| 8 | `BUILD_NO_ARTIFACT` | the run is done but delivered no branch (exit 96, `artifacts_error`, or a recipe without artifacts) |
| 75 | `BUILD_TIMEOUT` | `build-wait --timeout-min` elapsed |

Codes 3–6 are the ones `request` already uses.

### D12 — Tests never build

Every test uses a fake `claude`, a local bare repository as `origin`, and temporary directories. A fake `gh` that exits 99
and records its call is on the `PATH` of the build tests: the suite fails if it is ever called. The kit's packing and
publishing run for real against small files and a local bare repository; the 40 MiB part size is a module constant the
tests lower. The one real build is the `[prod-verify]` task, in a cloud session.

## Risks and unknowns

- **UNKNOWN.** Whether GitHub keeps, counts or bills the unreachable objects of a deleted branch in a private repository,
  and for how long. Mitigation: one branch per build, deleted after use, pruned after three days; measure repository size
  before and after the real build.
- **UNKNOWN.** The largest push the cloud git proxy accepts (98.5 MB is the largest measured). `max_mb` defaults to 300
  and the real build reports it.
- **UNKNOWN.** The iOS route. The placeholder of D9 is the only thing implemented.
- **HYPOTHESIS.** Queue contention between builds and tests on one runner (D5).
- **HYPOTHESIS.** A cold runner's first Android build fits `timeout_min` 75: the measured cold Gradle time is 739–1755 s
  plus 107 s for the SDK, so there is margin, but it depends on the runs that hit HTTP 429 from Maven Central.
- **Risk.** The artifact of a public repository is exposed for the minutes the branch lives. Guarded by D9.
- **Risk.** Deleting a remote branch is the one destructive remote operation here. It is limited to the toolkit's own
  transient ref, follows a verified fetch, is never forced, and can be switched off per call.
- **Risk.** A change to the brief retires live runners: the next test run after installing pays a cold launch.
