# Proposal — memory-guard

## Why

On a laptop where many Claude Code sessions run inside the desktop app, the user's systemd-oomd killed the whole app
twice in one day: every session, every supervisor and everything they had started died at once, and nothing came back
until someone opened the app again. Each death also costs a large share of the plan's usage, because every
supervisor then has to be revived cold.

The app lives in a desktop-created scope (`app.slice/app-com.anthropic.Claude-<pid>.scope`, plus a smaller
`app-gnome-…` scope). Everything a session starts without detaching lives in that same cgroup: the session processes,
and also every `heavy-job run|hold` job (test suites, e2e, emulators), because `run` starts the job as a child of the
session. systemd-oomd monitors the user's service cgroup with a memory pressure limit and, when it fires, kills the
whole leaf cgroup with the most reclaim activity. With the jobs inside the app's scope, that cgroup is the app.

Nothing in the toolkit (1) keeps heavy jobs out of the app's cgroup, (2) refuses a new heavy job while the user's
memory pressure is already high, (3) staggers the revival of supervisors after the app returns (today all of them
are woken in the same pass), (4) keeps a history of memory pressure and of the app's size to know how many live
sessions fit, or (5) lets the machine tell systemd-oomd that the app is the last thing to kill.

The standing goals this change serves: no more machine-wide hangs or app deaths from memory, and nothing stays
stopped waiting for a human after a restart of the app.

## What Changes

- **Jobs out of the app's scope.** `heavy-job run` and `heavy-job hold` (not `--detach`, which already runs in its own
  unit) start the command in its own transient user scope `heavy-job-run-<id>.scope` through
  `systemd-run --user --scope`, with the same cgroup limits the detached units get (`CPUWeight`, `MemoryHigh`,
  `IOWeight`). The terminal output, exit code, pid, `HEAVY_JOB_ID` mark, slot fds, sweep, `nice` and I/O priority stay
  as they are. Without a user systemd (or when the scope cannot be created) the job runs as today. `run` also asks
  the kernel to stop the job when its wrapper dies (`PR_SET_PDEATHSIG` plus a guard that stops all of its processes), so a job whose session died with the app does
  not keep its slot and memory.
- **Admission by real pressure.** A new compile-and-test job is not admitted while the memory pressure of the user's
  service cgroup (PSI `some avg10`) or the size of the app's scopes (a percentage of the RAM) is above a configurable
  limit. `heavy-job status` says which limit holds the queue.
- **Staggered revival.** `supervisor-lock revive` wakes nobody while `heavy-job memory` answers WAIT, and at most N
  targets per pass (configurable; by default all, as today). A target held back keeps its attempt count.
- **Memory samples.** `heavy-job sample` appends one line (user pressure, RAM and swap, size of the app's scopes,
  session processes, running jobs) to a rotated file of the state; the supervisor watchdog service runs it each pass
  when the `heavy-jobs` module is installed. `heavy-job samples` summarises the series and how many live sessions fit.
- **systemd-oomd preference for the app (opt-in).** `heavy-job oom-avoid status|apply|reset` reads or sets, at
  runtime and only at user level, `ManagedOOMPreference=avoid` on the app's scopes (and the desktop shell). It is off
  by default and applies only while a heavy job runs outside the app, so that systemd-oomd picks the job first.
- **Config.** New keys in the `heavy-job` and `supervision` config pieces, neutral by default; the toolkit names no
  machine.

## Capabilities

### New Capabilities

- `memory-guard`: heavy jobs outside the app's cgroup, admission by memory pressure, staggered revival, the memory
  sample series and the opt-in systemd-oomd preference.

### Modified Capabilities

None as a delta: the `heavy-job-semaphore-gaps` and `memory-wait-audit` behaviours stay; this change adds new
requirements in its own capability.

## Impact

- `global/scripts/heavy-job` (run, hold, status, new `sample`, `samples`, `oom-avoid`), `global/config/heavy-job.json`,
  `global/contracts/heavy-job.yaml`.
- `global/scripts/lib/supervisor/revival.py` (three lines) and a new `global/scripts/lib/supervisor/memory_gate.py`;
  `global/config/supervision.json`.
- `global/systemd/supervisor-watchdog.service.in` and `scripts/toolkit/services.py` (one optional `ExecStart` line).
- Docs: `global/rules/trabajos-pesados.md`, the supervisor references `piezas-opcionales.md` and `cambios.md`, README.
- New tests: `scripts/toolkit/tests/pieces/test_heavy_job_scope.py`, `test_heavy_job_pressure.py`,
  `test_heavy_job_samples.py`, `test_heavy_job_oom_avoid.py`, `test_supervisor_memory_gate.py`.
- Out of scope: relaunching the app (change `app-relaunch`), the remote-control wakes (change
  `revive-task-never-prompts`), the task watchdog. Nothing here needs root.
