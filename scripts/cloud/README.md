# Cloud scripts

Tools for Claude Code cloud sessions (claude.ai/code). They belong to this repository and are not installed by
`install.sh`; another project copies what it needs into its own `scripts/cloud/`.

| File | What it is |
|------|------------|
| `android-env.sh` | **Android build preset**: SDK, NDK, CMake and JDK 17 for a cloud session, plus a Gradle runner with retries. |
| `android-probe.sh` | Measures a cloud session and builds a release bundle of a throwaway Expo app with the preset. Not a gate. |
| `contract-probes.py` | `python3 scripts/cloud/contract-probes.py <piece>...`: installs the toolkit with `examples/override-full` into a throwaway `HOME` and runs only the contract probes of the named pieces (`NO_CONTRACT` for a name without one). A step of the `affected` suite. |
| `disk-probe.py` | Measures what the fallback runner's disk watchdog relies on (file system and device of the clone, a deleted file held open, per-thread file tables, `pidfd_getfd`, `statvfs`), then runs its `RunDiskBoundTests`. Not a gate. |
| `oomd-probe.py` | Read-only: prints whether the session has a user systemd manager, `/proc/pressure/memory` and `systemd-oomd` (`oomctl dump`); creates no memory pressure. Exit 0 whatever it finds, 3 when it could not measure. Not a gate (suite `oomd-probe`). |
| `full-suite.sh` | The `full` suite: the validator, the privacy check, the contract check, the toolkit's `discover` tests (each file in its own process, three at a time for every two cores; `FULL_SUITE_WORKERS=N` for another number, `FULL_SUITE_SHARDS=1` for series) and, next to them, `examples/override-full/try.sh`. The contract tests are part of `discover`: the contracts step reads how they ended there. Runs every step and ends with a `tests/failures/errors` summary line (`expected_failures` apart, when there are any), after the seconds each step took. |
| `suite_shards.py` | The parallel `discover` step: `plan` splits the test files under `scripts/toolkit/tests` into shards (`--shards 0`: one per file), the longest first by the seconds in `suite-seconds.json` or, for a file that is not there, its number of test methods, and verifies each file is in exactly one; `run` runs each shard in its own process with its own HOME and TMPDIR, `--workers` at a time, kills one that overstays `--timeout` and names it, prints the shards' output one after another, says the seconds of each file and the processor used, writes how every test ended (`--record`) and fails when the shards ran another number of tests than `discover` finds, or other ones, with their names; `names` lists what `discover` finds in a checkout, with the same short mark a run prints for the tests that ended. |
| `repeat-test.py` | `TIMES MODULE [NEIGHBOUR ...]`: runs one test file many times while others run beside it, to tell a race that shows once in a while from one that is gone; prints the rounds of each and the last lines of every one that failed. Refuses to run outside a cloud session. Not a gate (suite `repeat-slot-release`: the tests of `heavy-job oom-avoid`, 20 times with five files beside them). |
| `opencode-stall-probe.py` | **Cloud runner only, never a developer's machine.** Task 0.6 of `fallback-opencode-engine`: counts the starts of `opencode run` that print nothing within 20 s (the stall of fact F16) and the longest time to the first line, in 20 starts on a quiet machine and 20 under one CPU burner per core, with the network open and, with `--network none`, inside `bwrap --unshare-net`. Bounded (about 10 minutes at most), own process groups, kills what it started. Exit 1 when the quiet phase stalls more than once in twenty. |
| `opencode-stall-probe.sh` | The `opencode-stall-probe` suite (`cloud-tests request --suite opencode-stall-probe`): refuses to run outside a cloud session (exit 2), installs `opencode-ai` at the pinned release (`OPENCODE_VERSION`, 1.19.6, the one the probes used) into a temporary prefix, checks bubblewrap and the reported version (exit 97 when it cannot), and runs `opencode-stall-probe.py --network both` under a hard time limit (`OPENCODE_PROBE_LIMIT_S`, 900 s). Task 0.6 of `fallback-opencode-engine`; not a gate. |
| `places-load.py` | The same jobs, asked for at once, with 3, 4 and 6 places, beside work of normal priority: when the last one and the median one end, and how much slower the work beside goes. Jobs, work beside and weights are the ones measured for `heavy-job`, scaled by the threads of the machine. Exit 1 when 6 places end later, 2 when the run is void. Refuses to run outside a cloud session, but for `--tiny`, a try that measures nothing. Not a gate (suite `places-load`). |
| `setup.sh` | Setup of this repository's cloud suites (`.claude/cloud-tests.json`): installs `socat`, `sqlite3`, `zstd`, `bubblewrap` and PyYAML only when missing; exits 97 when it cannot. |

## The opencode stall probe

```bash
~/.claude/scripts/cloud-tests request --suite opencode-stall-probe       # the cloud suite: installs the pinned opencode itself
python3 scripts/cloud/opencode-stall-probe.py --opencode "$(command -v opencode)" --network both   # by hand, in a cloud runner
```

By hand, run it in a cloud runner that has opencode installed and bubblewrap (`--network none` and `both` need it); stop at the
first sign of trouble with Ctrl-C, which kills everything it started. It prints one line per start and a `SUMMARY` per
phase. The four phases (quiet and loaded, network open and none) matter because on 2026-12-21 the stall was traced to
opencode's background install of its plugin package, which needs the internet: with a route out the stall was frequent
once a run lasted more than about ten seconds, with no route out (or only the fallback relay) it never showed. Paste the
four summaries into `openspec/changes/archive/2027-01-01-fallback-opencode-engine/design.md` (fact F16) and tick task 0.6 only when the quiet
phases stall at most once in twenty.

## Android build preset

```bash
bash scripts/cloud/android-env.sh prepare                       # once per session; idempotent
eval "$(bash scripts/cloud/android-env.sh env)"                 # ANDROID_HOME, ANDROID_SDK_ROOT, JAVA_HOME, PATH
bash scripts/cloud/android-env.sh gradle-props android          # JDK toolchain and, when needed, the image's NDK
bash scripts/cloud/android-env.sh gradle android :app:bundleRelease
```

Why each step is there, measured on 2026-11-24/25 in cloud sessions (Ubuntu 24.04, 4 CPUs, 15 GB, about 60 GB free disk,
root, no KVM, Java 21 and Node 22 preinstalled, no Android SDK, no Java 17):

- **SDK from a Docker Hub image.** `reactnativecommunity/react-native-android` pulls in 46–87 s; copying its SDK
  (3 GB: platform 37, build-tools 37.0.0, NDK 28.2, CMake 3.30.5) takes 13–23 s. Docker Hub is reachable by default.
- **JDK 17 from the same image.** The session has none. A Debian JDK also needs its `/etc/<jdk name>` folder, or the
  JVM stops with "Error loading java.security file"; the preset copies both.
- **NDK override.** React Native 0.88 asks for NDK 27.1; the image brings 28.2. Building with 28.2 works: 19 native
  tasks, a 43 MB bundle with arm64-v8a, armeabi-v7a, x86 and x86_64.
- **Retries.** Maven Central answers 429 now and then from the shared exit address, and a plugin lookup right after one
  fails again at once. The preset waits 120 s and retries, up to 6 attempts within 45 minutes.
- **Time.** On a new runner, `prepare` takes about 107 s (64 s pull, 41 s copy) and a cold `bundleRelease` of the
  blank Expo 58 app takes 739–1755 s of Gradle depending on the run (893–1885 s in all). With a warm Gradle cache
  (3 GB) the same build takes 344 s of Gradle and 407 s in all: most of a cold build is downloading and configuring,
  not compiling. A cloud-tests runner keeps its disk while it lives, also across a restart of its
  machine, so the SDK and the Gradle cache survive from one run to the next; a new runner starts cold.

## Getting a build back

An Android build is a request to the project's cloud runner, like a test suite: `cloud-tests build <target>` queues it
and prints `BUILD_RUN <id>`, `cloud-tests build-wait <id>` waits (run it in the background) and `cloud-tests build-fetch
<id>` brings the files. The target is a `builds` entry of `.claude/cloud-tests.json` that names a recipe suite (the one
that compiles), the `artifacts` globs to keep, and optionally `max_mb` (default 300), `allow_public` and `note`.

- **How the files travel.** The runner packs the files into parts of at most 40 MiB, with a manifest of their sha256
  sums, and pushes them as an orphan branch `cloud-artifacts/<run>` of the project's own remote. Nothing else leaves the
  cloud session and no `gh` is needed.
- **Verification.** `build-fetch` fetches only that branch into a scratch repository and checks the branch tip, the run,
  the commit and the tree against the ledger entry, then every size and sha256. Only then are the files moved to
  `.claude/context/cloud-builds/<id>/` (or `--dir`). A failed check writes nothing and keeps the branch as evidence.
- **Deletion.** After a good fetch the branch is deleted from the remote (`--keep-branch` leaves it). A branch nobody
  fetched is pruned by the next `build` after 3 days, and `status` lists it with its age.
- **Public repositories.** The files would be world readable, so a public repository needs `"allow_public": true` in
  the target; without it `build` answers `BUILD_PUBLIC_REPO`.
- **Domains.** The cloud environment needs the domains of the next section; the build itself only talks to the
  project's remote through the runner's own git access.
- **Signing.** The files are unsigned or debug builds. A release is signed on this machine, on the downloaded file.

### iOS

Only macOS compiles iOS, so an iOS target (`"platform": "ios"`, with `workflow`, optionally `inputs`, `ref` and
`artifact`) starts the project's own GitHub Actions workflow on a macOS runner and needs `gh`. It is launched by hand and
only when publishing a version, never as a routine check, and the workflow may start only by hand: `build` refuses one
with another trigger (`BUILD_WORKFLOW_NOT_MANUAL`). The Apple signing certificates are the developer's: no session
creates them or stores them as secrets of the project's Actions.

## Network the cloud environment needs

The environment's network access is **Limited** with package managers allowed. An Android build also needs these
domains in the environment's allowed list (claude.ai/code, environment settings, Network access); without them the
proxy answers 403 "no rule or network setting allows this host":

- `*.google.com` (Google's Maven: `dl.google.com`, `maven.google.com`)
- `repo.reactnative.dev` (Maven Central redirects React Native's AAR there)
- `jitpack.io`, `*.jitpack.io` (libraries published on JitPack)

Speech and model work also needs `huggingface.co`, `*.huggingface.co`, `*.hf.co`, `elevenlabs.io`, `*.elevenlabs.io`,
`openai.com`, `*.openai.com`. `bash scripts/cloud/android-probe.sh --net-only` checks all of them in seconds.

## Environment setup script and caching

- The environment's **setup script** (environment settings, Setup script) runs as root on the first session; its
  result is a filesystem snapshot that later sessions start from, also the sessions the CLI launches. Measured on
  2026-11-25 (UTC): a stamp the script wrote at 02:19 was present on a machine booted at 02:22. Changing the allowed
  domains at about 02:30 rebuilt it: the next session wrote a new stamp at 02:32, and that stamp was still present on a
  machine booted at 06:11. Documented: cached only when it ends in about 5 minutes; expires after about 7 days; also
  rebuilt when the script changes.
- A **SessionStart hook** in the repository runs on every session and is not cached.
- The Android SDK stays out of the environment's setup script: the script is shared by every repository using that
  environment, every edit rebuilds the snapshot for all of them, and the SDK is only about 75 s of a half-hour build.

## One environment

Keep a single cloud environment. The CLI uses one environment and cannot choose one per invocation, so a runner that
launches sessions from the CLI cannot use more. Split off a separate environment only when paid-API secrets are added to
one (speech, models), so that they do not reach every repository's sessions.
