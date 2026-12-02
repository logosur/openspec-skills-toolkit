# cloud-build-artifacts Specification

## Purpose

Describes how the files an Android cloud build produces get back to the developer's machine: the runner packs them with
checksums and publishes them on a temporary branch, and `build-fetch` downloads them, verifies them and deletes the
branch. It exists because a build output of tens of megabytes needs a way back from a cloud session, and nothing is
trusted until its size and hashes match.

## Requirements

### Requirement: The kit packs the declared artifacts after a green build

When a request carries `artifacts` and the command exits 0, `cloud_tests_kit.py` SHALL, before writing `result.json`, pack the matching files into parts and a manifest under `<tmp>/<run>.artifacts/`, and SHALL skip packing when the command exits non-zero.

#### Scenario: Two files are packed with the right parts and hashes

- **GIVEN** a checkout with `out/app.aab` of 10 bytes and `out/app.apk` of 9 bytes, `artifacts: ["out/*.aab",
  "out/*.apk"]` and `PART_BYTES` set to 8 by the test
- **WHEN** the kit packs the request
- **THEN** `manifest.json` lists both files with `bytes`, the sha256 of each whole file and parts `app.aab.part.00`,
  `app.aab.part.01` and `app.apk.part.00`, `app.apk.part.01`
- **AND** the concatenation of the parts of each file equals the file

#### Scenario: A red build packs nothing

- **GIVEN** a command that exits 3 and artifacts that exist
- **WHEN** the kit runs the request
- **THEN** no artifacts directory is created and `result.json` has `exit: 3` and no `artifact_branch`

#### Scenario: No match

- **GIVEN** a green command and a glob that matches nothing
- **WHEN** the kit runs the request
- **THEN** `result.json` has `exit: 96` and an `artifacts_error` that names the glob

#### Scenario: Name clash

- **GIVEN** `a/app.apk` and `b/app.apk` both matched
- **WHEN** the kit packs
- **THEN** `exit` is 96 and `artifacts_error` names `app.apk`

#### Scenario: The size cap

- **GIVEN** matched files totalling more than `max_mb`
- **WHEN** the kit packs
- **THEN** `exit` is 96 and `artifacts_error` says the size and the cap, and no file was split

#### Scenario: A glob cannot leave the checkout

- **GIVEN** a symlink inside the checkout that points to a file outside it, matched by a glob
- **WHEN** the kit packs
- **THEN** that file is not included

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** each glob is expanded relative to the checkout root; only regular files inside the checkout are kept, sorted and deduplicated
- **AND** each file becomes parts named `<basename>.part.NN` (NN two digits from `00`, each at most `PART_BYTES` = 40 MiB) and `manifest.json` has `version`, `run`, `target`, `commit` (the request's `sha`), `tree` and, per file, `name`, `path`, `bytes`, `sha256` and `parts`
- **AND** packing fails with a one-line reason when no file matches, when two files share a basename, or when the total size exceeds `max_mb` (checked from file sizes before any file is read)

### Requirement: The kit publishes the artifacts on an ephemeral branch before the result

After packing, the kit SHALL push the artifacts directory as one orphan commit to the checkout's `origin` as `refs/heads/cloud-artifacts/<run>`, push no other ref and delete no ref, and SHALL set `exit` to 96 with one-line `artifacts_error` on any failure while still writing `result.json`.

#### Scenario: A real push to a local bare repository

- **GIVEN** a checkout whose `origin` is a local bare repository and a green command that writes `out/app.aab`
- **WHEN** the kit runs the request
- **THEN** the bare repository has the branch `cloud-artifacts/<run>` and no other new branch
- **AND** that branch holds `manifest.json` and the parts, as one commit with no parent
- **AND** `result.json` has `exit: 0`, the branch name, the commit and the file list

#### Scenario: The assistant's identity is refused

- **GIVEN** an identity whose name contains `Claude`
- **WHEN** the kit publishes
- **THEN** nothing is pushed and `result.json` has `exit: 96` and an `artifacts_error` that mentions the identity

#### Scenario: A rejected push is retried and then reported

- **GIVEN** an `origin` that refuses every push
- **WHEN** the kit publishes
- **THEN** three attempts are made, `exit` is 96 and `artifacts_error` carries the last git message

#### Scenario: Exit 96 is never reused

- **GIVEN** a ledger run done with `exit: 96`
- **WHEN** the same build is requested again
- **THEN** a new run is queued, not `REUSE`

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the commit is made in a scratch repository inside the artifacts directory, with up to three push attempts, and is refused when `git var GIT_AUTHOR_IDENT` names the assistant or its vendor (case-insensitive `claude` or `anthropic`)
- **AND** on success `result.json` carries `artifact_branch` (`cloud-artifacts/<run>`), `artifacts_commit` (the pushed commit) and `artifacts` (`name`, `bytes`, `sha256` per file)
- **AND** exit 96 is a retryable exit that is never reused

### Requirement: The runner brief is version 4 and reports the artifact fields

`BRIEF_VERSION` SHALL be 4. The brief SHALL tell the runner to copy `artifact_branch`, `artifacts_commit`, `artifacts` and
`artifacts_error` from `result.json` into the result JSON it publishes, to leave `cloud-artifacts/<run>` alone, and to
push no branch other than the results branch. It SHALL NOT mention workflows or GitHub Actions. A runner recorded with
brief version 3, or without the current kit digest, SHALL NOT be sent further runs, and the next dispatch SHALL launch a
fresh runner.

#### Scenario: The brief names the fields and the single exception

- **WHEN** `cloud-tests brief` is printed
- **THEN** it contains `artifact_branch`, `artifacts_error` and `cloud-artifacts/`
- **AND** it names the results branch as the only branch the runner pushes
- **AND** the module constant `BRIEF_VERSION` is 4

#### Scenario: A version 3 runner is replaced

- **GIVEN** a ledger whose runner has `brief_version: 3` and a queued build
- **WHEN** the queue is dispatched
- **THEN** a new runner is launched with the version 4 brief and the old one is listed in `retired`

### Requirement: build-fetch brings the artifacts back and verifies them

`cloud-tests build-fetch <run> [--dir DIR] [--keep-branch]` SHALL, for a done run with exit 0 and `artifact_branch`, fetch only `refs/heads/cloud-artifacts/<run>` of `origin` into a scratch bare repository, verify everything against the ledger and the manifest, and only then move the files to `DIR` (default `.claude/context/cloud-builds/<run>/` of the working tree).

#### Scenario: A good artifact is fetched, joined and verified

- **GIVEN** a done run and a `cloud-artifacts/<run>` branch made by the kit in a local bare `origin`
- **WHEN** `cloud-tests build-fetch <run>` runs
- **THEN** it exits 0, the file in the default directory has the manifest's sha256, and the output has one hash line and
  `BUILD_FETCHED`
- **AND** the checkout's own refs and working tree are unchanged

#### Scenario: A manifest of another commit is refused

- **GIVEN** a branch whose manifest `commit` differs from the ledger entry's `sha`
- **WHEN** `cloud-tests build-fetch <run>` runs
- **THEN** it exits 1 with `BUILD_VERIFY_FAILED` naming `commit`, writes nothing to the destination and leaves the branch

#### Scenario: A manifest of another tree or run is refused

- **GIVEN** a branch whose manifest `tree` or `run` differs
- **WHEN** `cloud-tests build-fetch <run>` runs
- **THEN** it exits 1 with `BUILD_VERIFY_FAILED` naming the field and writes nothing

#### Scenario: A corrupted part is refused

- **GIVEN** a branch where one byte of a part was changed
- **WHEN** `cloud-tests build-fetch <run>` runs
- **THEN** it exits 1 with `BUILD_VERIFY_FAILED` naming the file and its sha256, writes nothing and leaves the branch

#### Scenario: A branch that is not the recorded commit is refused

- **GIVEN** a result with `artifacts_commit` X and a remote branch whose tip is Y
- **WHEN** `cloud-tests build-fetch <run>` runs
- **THEN** it exits 1 with `BUILD_VERIFY_FAILED`

#### Scenario: A run that is not finished or has no branch

- **GIVEN** a queued run, and separately a done run without `artifact_branch`
- **WHEN** `build-fetch` runs for each
- **THEN** the first exits 3 with `BUILD_NOT_READY` and the second exits 8 with `BUILD_NO_ARTIFACT`

#### Scenario: Fetching twice is safe

- **GIVEN** a run already fetched, with the branch deleted
- **WHEN** `cloud-tests build-fetch <run>` runs again
- **THEN** it exits 0 and prints the same hash lines, with `already local`

#### Scenario: Nothing is left to fetch

- **GIVEN** a done run whose branch is gone and whose files are not on disk
- **WHEN** `cloud-tests build-fetch <run>` runs
- **THEN** it exits 1 with `BUILD_BRANCH_GONE` and says to request a new build

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the manifest's `run`, `commit` and `tree` must equal the ledger entry's, and the fetched tip must equal `artifacts_commit` when recorded
- **AND** the parts of each file are joined and its size and sha256 must equal both the manifest and the result JSON's `artifacts`
- **AND** it prints one `<sha256>  <size>  <path>` line per file and `BUILD_FETCHED <run> <n> file(s) in <dir>`, saying the files are not signed for a store and that signing is local
- **AND** it records the directory and hashes in the ledger and removes the scratch directories on every exit path

### Requirement: The artifact branch is deleted only after a verified fetch, and only the toolkit's own

After the files are verified and moved, `build-fetch` SHALL delete `cloud-artifacts/<run>` on `origin` with a plain
`git push origin --delete`, never forced, unless `--keep-branch` is given; a failure to delete SHALL be a warning and not
fail the fetch. `build-fetch` and the pruning below SHALL delete only a branch whose name is `cloud-artifacts/` plus a run
id recorded in this project's ledger.

#### Scenario: The branch is deleted after success

- **GIVEN** a good fetch
- **WHEN** it finishes
- **THEN** `git ls-remote origin refs/heads/cloud-artifacts/<run>` is empty and the output says the branch was deleted

#### Scenario: --keep-branch keeps it

- **WHEN** `cloud-tests build-fetch <run> --keep-branch` runs on a good artifact
- **THEN** the branch is still on `origin`

#### Scenario: A foreign branch with the same prefix is never touched

- **GIVEN** `origin` holds `cloud-artifacts/other-6f1a` that no ledger run names
- **WHEN** a fetch and a prune run
- **THEN** that branch is still on `origin`

#### Scenario: A failed deletion does not fail the fetch

- **GIVEN** an `origin` that refuses ref deletion
- **WHEN** the fetch of a good artifact finishes
- **THEN** it exits 0 with a warning and the files are in place

### Requirement: Unfetched artifact branches are pruned and shown

`cloud-tests build` SHALL, before queuing, delete `cloud-artifacts/<run>` for each run of the project's ledger that has an
`artifact_branch`, was never fetched and finished more than three days earlier (`BUILD_BRANCH_TTL_S`, replaceable by an
environment variable), under the safeguards of the previous requirement, and SHALL report each deletion on one line. A
failure to prune SHALL NOT stop the build. `cloud-tests status` SHALL list each unfetched artifact branch with its run and
age.

#### Scenario: A stale branch is pruned by the next build

- **GIVEN** a done run with `artifact_branch` finished four days ago, never fetched, and its branch on `origin`
- **WHEN** `cloud-tests build X` runs
- **THEN** the branch is gone from `origin` and the output has one `PRUNED cloud-artifacts/<run>` line

#### Scenario: A recent branch is kept

- **GIVEN** the same run finished one day ago
- **WHEN** `cloud-tests build X` runs
- **THEN** the branch is still on `origin`

#### Scenario: Status lists unfetched branches

- **GIVEN** a done run with an unfetched `artifact_branch`
- **WHEN** `cloud-tests status` runs
- **THEN** a line names the run, the branch and its age in hours

### Requirement: A real Android build in a cloud session returns a verified bundle

The repository SHALL contain a build target over its own Android probe so the whole route can be checked in a real cloud session without a real app, and `[prod-verify]` SHALL run `cloud-tests build` and `build-fetch` on it and record the sha256, size, ABIs and durations of the bundle.

#### Scenario: The probe copies the bundle out

- **GIVEN** `ANDROID_PROBE_OUT` set and a bundle at the probe's output path
- **WHEN** the end of the probe runs
- **THEN** the bundle is in `ANDROID_PROBE_OUT`, and without the variable nothing is copied

#### Scenario: [prod-verify] the real route

- **GIVEN** the branch with this change pushed and a cloud runner at brief version 4
- **WHEN** `cloud-tests build android-probe`, `build-wait <run>` and `build-fetch <run>` are run
- **THEN** `BUILD_DONE` and `BUILD_FETCHED` are printed, the downloaded `.aab` has a sha256 equal to the manifest's, it is
  at least 30 MB, and `unzip -l` lists `base/lib/` folders for `arm64-v8a`, `armeabi-v7a`, `x86` and `x86_64`
- **AND** `git ls-remote origin 'refs/heads/cloud-artifacts/*'` no longer lists the run

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the suite's command is `scripts/cloud/android-probe.sh` with `ANDROID_PROBE_OUT` set to a folder inside the checkout
- **AND** the `builds` target has `allow_public: true` (this repository is public and the probe builds a throwaway app) and `artifacts` matching the bundle
- **AND** the probe copies the bundle to `ANDROID_PROBE_OUT` when it exists
