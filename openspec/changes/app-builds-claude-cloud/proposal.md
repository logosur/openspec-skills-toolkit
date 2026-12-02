# Proposal — app-builds-claude-cloud

## Why

The rule "apps are compiled in the cloud, never on the developer's machine" is enforced (`app-build` kind, exit 77, the
gate), but the cloud it points to is a GitHub Actions workflow of each project (`cloud-tests build` dispatches a
`workflow_dispatch` run and downloads its artifact with `gh`). The developer has ruled GitHub Actions out, for tests and
for builds: tests belong in Claude Code cloud sessions (the 2026-11-13 order that created `cloud-tests`), and the Android
builds were meant to use the same cloud. A first measurement already exists: a 43 MB Android bundle with four ABIs built
in 344 s in a cloud session (see `scripts/cloud/README.md`).

This change moves the build route from Actions to the Claude cloud runner that `cloud-tests` already operates, and
settles the one open question of that route: how a build artifact (tens of MB) gets back to the laptop.

It **supersedes §2 of `multiagent-audit-2026-12`** ("Cloud build channel: the project's GitHub Actions workflow") and the
parts of its tasks 1.5 and 3.x that implement it. Everything else in that change (the `app-build` kind, the gate, exit 77,
the exclusion list) stays.

## What Changes

- **Builds are cloud suites.** A recipe target under `builds` points at a suite of the same recipe and lists the files the
  build produces (`suite`, `platform`, `artifacts`, optional `timeout_min`, `max_mb`, `allow_public`, `note`). The keys of
  the Actions design (`workflow`, `inputs`, `ref`, `artifact`) are rejected with a clear message and exit 2.
- **`build` is a `request`.** `cloud-tests build <target>` queues the target's suite through the existing ledger, queue,
  usage-limit hold, dedupe and runner reuse, and prints `BUILD_RUN <run>` plus the usual `SENT|QUEUED|WAIT|REUSE` line.
  `build-wait <run>` waits on the ledger. The GitHub CLI is never called.
- **Artifact return channel: one ephemeral branch per build.** After a successful command, the runner kit packs the
  declared files (parts of 40 MiB, a manifest with sha256) and pushes them as an orphan commit on
  `cloud-artifacts/<run>`. The result JSON names the branch. `build-fetch <run>` fetches that one ref into a scratch
  repository, joins the parts, checks size, sha256 and the manifest's run, commit and tree, writes the files, and only
  then deletes the branch (a cloud session cannot delete branches, the laptop can). Why this and not a release asset, the
  results branch or external storage is in `design.md` (D1).
- **iOS has no route.** A `platform: ios` target answers `BUILD_NO_ROUTE` with its own exit code. Nothing is queued,
  nothing is built locally and nothing goes to Actions. The code keeps one marked placeholder for the developer's pending
  decision.
- **Public repositories need an explicit opt-in.** A branch of a public repository is world-readable while it exists, so
  `build` refuses unless the target carries `allow_public: true`.
- **Local refusals and texts follow.** The `app-build` refusal (gate and `heavy-job`) tells the session to use
  `cloud-tests build` on the Claude cloud runner; the rule `trabajos-pesados`, the supervisor skill references, the
  docstrings and the module notes lose every mention of Actions; the load-test sentence says load tests go to
  `cloud-tests`, never to a project workflow. Signing stays local, on the fetched file.
- **The runner brief moves to version 4** and the kit changes, so every live runner is retired at its next dispatch.

## Capabilities

### New Capabilities

- `cloud-app-builds`: the `builds` recipe section, `build` and `build-wait`, deduplication, iOS, the public-repository
  guard, fallback and exclusion behavior, the local refusal text, and the shipped texts.
- `cloud-build-artifacts`: packing and publishing the artifacts in the cloud, the result fields, the brief, `build-fetch`,
  verification, cleanup of the artifact branch.

### Modified Capabilities

None in `openspec/specs/` (the earlier build requirements were never archived into a capability). The Actions-based
requirements of `multiagent-audit-2026-12` are superseded as stated above.

## Impact

- Code: `global/scripts/cloud-tests`, `global/scripts/lib/cloud_tests_kit.py`, `global/scripts/lib/app_build_policy.py`,
  `global/contracts/cloud-tests.yaml`, `global/config/` (unchanged keys), `scripts/cloud/android-probe.sh` (copies the
  bundle out for the real-build check), this repository's `.claude/cloud-tests.json`.
- Texts: `global/rules/trabajos-pesados.md`, `global/modules/heavy-jobs.yaml`, `global/scripts/heavy-job` docstring,
  `global/skills/supervisa-sesiones/reference/{cambios,piezas-opcionales}.md`, `scripts/cloud/README.md`, `README.md` if it
  mentions builds.
- Tests: `TestBuilds` in `scripts/toolkit/tests/pieces/test_cloud_tests.py` is rewritten; new tests for the kit, the
  policy text and the no-Actions guarantee.
- Not in this repository (done by the global configuration session, see tasks §9): the private override's copy of the rule,
  the machine's private rule-detail file and the private supervisor reference on cloud tests.
- Not touched here: the recipes and workflows of other projects. Their supervisors retire their Actions workflows and
  point their `builds` at a suite when they are resumed; the migration shape is in `design.md` (D9).

## Out of scope

- An iOS route (the developer has not chosen one).
- Signing, store upload and release scripts of any project.
- Cloud tests of this repository's own suite (a separate change on its own branch edits the same recipe file; see
  `tasks.md` §8).
