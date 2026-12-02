# Proposal — heavy-job-low-priority

## Why

`heavy-job` limits how many heavy jobs run at once, but launches each of them at normal CPU and disk priority. An
Android Gradle build (ten `clang++` processes plus the Kotlin daemon on an 8-core laptop) ran inside its slot and
froze the desktop with a load average of 47.

The developer approved lowering the priority of every heavy job: when the laptop is idle they run as fast as before,
and when he uses it the desktop goes first.

## What Changes

- **Lowered priority for everything `heavy-job` launches.** `run`, `hold` and both `run --detach` back ends (the
  `systemd-run --user` unit and the `setsid` fallback start the same runner, which launches the command through
  `cmd_run`) start the command with a lowered CPU niceness and a lowered best-effort I/O priority. The children
  inherit both.
- **Three keys in the `heavy-job` config piece.** `nice` (integer 0-19, default 10, 0 leaves it untouched),
  `io_priority` (best-effort level 0-7, default 7, `null` leaves it untouched) and `nice_by_kind` (a `--kind` to
  niceness map that replaces `nice` for that kind, default `{}`). A wrong value falls back to its default with one
  stderr line and never aborts the job.
- **Safe by construction.** Niceness only ever goes up; a missing `ioprio_set` syscall or a refused call is skipped
  silently; exit code, output, slot accounting, `HEAVY_JOB_ID` propagation and orphan cleanup are unchanged. `status`
  needs no change.
- **Documentation.** The script docstring, the shipped config piece and the `trabajos-pesados` rule describe the
  behavior and the keys.

## Capabilities

### New Capabilities

- `heavy-job-priority`: CPU and disk priority of the commands `heavy-job` launches, and its configuration.

### Modified Capabilities

None: the existing `heavy-job-semaphore-gaps` requirements are untouched.
