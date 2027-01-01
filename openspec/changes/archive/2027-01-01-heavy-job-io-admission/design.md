# Design — heavy-job-io-admission

Marks: **FACT** (read in the code at the cited place, or measured by the audit), **INFERENCE** (follows from facts, not
observed), **UNKNOWN** (not measured; the task or the report that will tell is named). Line numbers are those of
`global/scripts/heavy-job` at the base of this branch (`origin/main`, bc2cb65) unless another file is named. The
measured machine is only «a machine with the disk almost full and its I/O saturated».

## Facts

- **FACT (rules today):** `admission_block` (1802; settle, then memory × weight, only while another heavy job runs) and
  `pressure_block` (1959; the user's memory PSI `some` avg10, and the app's share of RAM). `pressure_block` is applied
  to every pool but light: `collect_status` (2785), `admission_context` (3560) and `wait_for_turn` (3678). So the short
  lane already waits for memory pressure; the docstring (91) says «compile-and-test pool only». Only the wait clock
  `pressure_wait_mark` is cpu-only (3680).
- **FACT (no cap by design):** the memory-pressure wait «has no cap and no automatic skip» (docstring 96–98,
  `pressure_wait_mark` 1982).
- **FACT (waiting holds no slot):** a waiter that probed and is blocked closes its slot fds (3708–3709) and sleeps.
- **FACT (one reading feeds three places):** `status`, the pass-by callback `can_start` and the real admission each
  evaluate the rules. `can_start` caches its answer by `(weight, need)` (3565).
- **FACT (short lane guard):** `short_lane_block` keeps short jobs out while a reserved cpu head waits with reason
  `memory` or `need-memory` (3541).
- **FACT (where a job works):** the ticket keeps `cwd` (`waiter_info`, 3793); the detached runner `chdir`s to the job's
  `cwd` (5083), so a waiter's `os.getcwd()` is its job's directory. `policy.Ticket` has no `cwd`
  (`heavy_job_policy.py` 128–138).
- **FACT (kind):** `resolve_kind` (3431–3439) takes `--kind`, else the classifier (`classify_argv` gives `install` to
  `npm ci`), else `light_kind_of`. So `--kind gate -- npm ci` is recorded as `gate`, while the command alone decides the
  group (`pool_for`).
- **FACT (run or hold):** the slot json says `mode: 'run'` for `run` and for a detached job (both through `cmd_run`,
  4682) and `mode: 'hold'` for `hold` (4776).
- **FACT (ledger):** `admitted` carries only `slots` (3705) and `history._apply` reads only `slots` from it
  (`heavy_job_history.py` 222–226); unknown fields of an event are ignored. No event says why a job waited.
- **FACT (samples):** `take_sample` (2102–2122) records memory PSI, RAM, swap and the app scopes; nothing about I/O or
  disk.
- **FACT (install order):** `plan.build` emits actions in `sorted(desired)` order (`scripts/toolkit/plan.py` 155) and
  `apply.install` runs them in that order, each file replaced atomically (`scripts/toolkit/apply.py` 19–33, 52–64).
  `scripts/heavy-job` and `hooks/heavy-job-gate` sort before `scripts/lib/…`. Some library files are installed `0755`
  (`global/modules/core.yaml` 23–25), so the mode cannot tell a module from a program.
- **FACT (imports):** `heavy-job` imports `heavy_job_classifier` (with a `from … import (…)`), `heavy_job_history` and
  `heavy_job_policy` with no guard (304–310); only `toolkit_config` is guarded (312–319). The gate loads `heavy-job` as a
  module (`global/hooks/heavy-job-gate` 259, `load` 167) and fails open; the tests load it the same way
  (`scripts/toolkit/tests/pieces/test_heavy_job.py` 32).
- **FACT (audit):** I/O PSI `some` avg300 72–85 % (peaks 98.85 %), `full` avg300 35–55 %; the disk 94–96 % full; swap
  in continuous use; memory PSI 3.3 % on average.
- **UNKNOWN:** how I/O `full` avg60 relates to the moments the machine felt hung. The new sample fields (D8) and the
  calibration (D9) answer it per machine.

## Settings (config piece `heavy-job`; all new)

| Key | Default | Valid | Meaning |
|---|---|---|---|
| `admission_io_full_max_pct` | 0 | 0–100 | I/O `full` avg60 limit; 0 = off |
| `admission_disk_min_free_gib` | 0 | ≥ 0 | free GiB minimum; 0 = off |
| `admission_disk_min_free_pct` | 0 | 0–100 | free share minimum; 0 = off |
| `admission_io_escape_after_min` | 20 | > 0 | D5 |
| `admission_disk_max_wait_min` | 30 | > 0 | D6 |

A new `io_settings()` reads them; a wrong value (type, range, 0 for the last two) falls back to its default with one
stderr line per process, as `fairness_settings` does. Fractions are accepted so tests work in seconds. The defaults go in
`CONFIG` (322–329) and in `global/config/heavy-job.json`.

## D1 — Which I/O reading

`/proc/pressure/io`, the `full` line, `avg60`. The limit is `admission_io_full_max_pct` (0 = off).

- System, not cgroup: the disk is one device shared by every process. System services, containers and the kernel's swap
  I/O stall the user's work without appearing in the user cgroup's `io.pressure`.
- `full`, not `some`: with `some` avg300 at 72–85 %, any useful `some` limit is exceeded almost all the time, so the gate
  would be shut or escaping (D5) for ever. `full` (every non-idle task stalled at once) is what a hang feels like, and
  it moves in the 35–55 % range where a limit can separate «busy» from «stuck».
- `avg60`, not `avg10`: waiters poll every 5 s and disk bursts last seconds. avg10 would admit in a lull and block on
  the next burst. avg60 smooths with no state of ours. Hysteresis on avg10 was rejected: it needs a stored state per
  pool for the same effect.
- No PSI file, or an unreadable one: no reading, no block (D7). `$HEAVY_JOB_IO_PRESSURE` (new) replaces the path.

## D2 — Which groups wait for I/O pressure

The build-and-tests group, the short lane, and a job of the «rest» group whose command is an install
(`classify_argv` or `light_kind_of` gives `install`), or an opaque command declared `--kind install`. Not typecheck,
lint or `light`. As for the group, the command decides and not `--kind`: `--kind gate -- npm ci` is gated. The result is
stored as `io_gated` (new) in the ticket and in the slot json (`waiter_info` 3790, `build_info` 3767).

Rejected: copying the memory-pressure precedent (no light job waits). Installs are the heaviest disk writers of all.
Rejected too: gating the whole rest group. `tsc` and linters mostly read from the page cache, and the rest group exists
so that they never wait behind a suite.

## D3 — Free disk

- Filesystems checked: the job's working directory and `$HOME` (package caches, and heavy-job's ledger, samples and
  detached jobs under `~/.local/state`; the slots live in `state_dir`, 474–480, not on disk), counted once
  when both are on one device (`st_dev`). Free space is `f_bavail × f_frsize` (what an unprivileged writer can use); the
  share is that over `f_blocks × f_frsize`.
- Blocks when any checked filesystem is below `admission_disk_min_free_gib` or below `admission_disk_min_free_pct`. Each
  key at 0 turns its half off.
- Every group, the rest group included: a full disk breaks every kind of job.
- `$HEAVY_JOB_DISK_FAKE` (new) names a JSON file `{realpath: {"avail_bytes", "total_bytes", "dev"}}`. With it set, only
  listed paths have a reading; a missing file or path means no reading.

Rejected: checking the temporary directory. It is often a `tmpfs`, which is memory and is already covered by the memory
rules; telling one from a disk needs the mount table.

## D4 — One function, one order

A new `resource_block(spec, weight, kind, cwd, …)` evaluates, in order: `admission_block`, memory pressure, I/O pressure
(D1, D2, with the escape of D5), free disk (D3), and returns the first block. `wait_for_turn` (3676–3683),
`admission_context.can_start` (3560–3571) and `collect_status` (2782–2787) call it, so `status` and admission never
disagree. The declared need (`need_block`) and the full-pool deferral stay after it, so the need timeout still means
«the need is the only rule». `can_start`'s cache key becomes `(weight, need, device of cwd)`; `policy.Ticket` gets an
optional `cwd` (default `''`), which the simulator ignores.

`short_lane_block` adds `io-pressure` and `disk` to the reasons of a reserved cpu head that keep short jobs out
(3541), so short jobs cannot starve such a head.

New block reasons: `io-pressure` and `disk`. Their `text` names the reading and the limit (disk: the path, the free GiB
and %, and the minimum).

## D5 — The I/O escape

The pressure may come from outside the semaphore (the browser's swap, another app). Waiting for it without a bound
would starve the queue for hours. So:

- `io-wait.json` (new, in the state directory) records since when the queue waits on `io-pressure`. It reuses
  `pressure_wait_mark` and `pressure_wait_info` with the file name as a parameter; `pressure-wait.json` behaves as today.
- A waiter that is allowed to probe and is blocked only by I/O pressure is admitted anyway when (a) the record is at
  least `admission_io_escape_after_min` (20) old, and (b) no slot is held by a `run` job with `io_gated` (D2). A held
  slot without a json counts as one. It prints one stderr line, the ledger marks `io_escape: true` and the other rules
  still apply.
- The clock measures how long the I/O reading has been above the limit with a gated job waiting. So every poll of a gated
  job (limit above 0) that did not pass the rule renews `io-wait.json`, keeping `since`, while the reading is above the
  limit: also a job that found no free slot or stands behind the queue and never evaluated the rule. Without that, in a
  full group the record expires (90 s without renewal, `$HEAVY_JOB_WAIT_FRESH_S` for tests) while the escaped job runs
  and the next waiter starts a new clock, one job per «duration + 20 min», which is what a per-waiter clock would do. A
  low or missing reading renews nothing. The reading is taken once per poll.
- Only an admission in which the I/O rule passed clears `io-wait.json`; an escape does not. So when the escaped job
  ends and the pressure persists, the next waiter escapes at its next poll instead of starting a new clock.
- The rule limits itself: once the escaped job runs, (b) is false until it ends. Under persistent outside pressure the
  semaphore runs one gated job at a time.
- Not counted in (b): `hold` jobs (an emulator never ends and would block the queue all day) and ungated rest-group
  jobs (a stream of `tsc` from several sessions would keep the escape shut for ever).
- Rejected: no cap, like memory pressure. Memory pressure risks systemd-oomd killing the app with every session in it,
  which justifies waiting without end; I/O pressure risks slowness. A bounded escape trades minutes of extra load for
  no starvation. Rejected: a per-waiter clock, under which each new head would restart it, one job per 20 min.
- **INFERENCE (the order «no más cuelgues»):** the escape adds one job only when no other gated `run` job runs, so the
  worst case is the load of one job on a disk that is busy without us.
- Deviation from the brief («si no corre nada del semáforo»): `hold` jobs and ungated rest-group jobs do not count, for
  the two reasons above.
- Two waiters of different groups may escape in the same poll; at most one extra job, once (INFERENCE from (b) being
  read without a lock).
- **FACT (added 2026-12-26, seen on a machine):** short jobs and installs keep (b) false too, and they could take the
  escape before the cpu head: the short lane reads the head's last-poll reason, which is `slots` just after a job ends and
  `pressure` or `settle` at other times. With one cpu slot the head stayed out while the slot was free. So outside the
  cpu pool the escape is also closed while the first cpu waiter arrived earlier, is reserved and fits in the free slots
  (`reserved_cpu_head_fits`). Cost: under lasting I/O pressure short jobs and installs wait behind the reserved cpu jobs
  that arrived before them.

## D6 — The disk bound

No escape: a job admitted into a full disk dies with ENOSPC and may leave half-written state. Instead, a waiter that
probes and whose blocking rule has been `disk` for `admission_disk_max_wait_min` (30) without a break exits 75. Its
message names the filesystem, the free space and the minimum. Like the need timeout, it leaves the queue with reason
`disk-timeout` and no tombstone, so a relaunch does not jump back to the head. `--max-wait` and `--no-wait` exit 75
earlier, as for every reason. `disk-wait.json` (new, same mechanism as D5) records since when the queue waits on
`disk`, for `status`; the timeout clock stays the waiter's own.

Rejected: the I/O escape for disk, and an unbounded wait (space only comes back if someone frees it).

## D7 — Fail open, never a guess

Unreadable PSI, a missing statvfs, a path outside the fake file: the rule does not block and `status` says
«sin lectura». The test sandbox points both variables to nonexistent paths, so no test reads the real machine.

## D8 — What is measured

- `admitted` and `cancelled` gain `waits`: seconds per block reason (`queue`, `slots`, `settle`, `memory`, `pressure`,
  `app-scope`, `io-pressure`, `disk`, `need-memory`, `passable`, `reserved`, `repo`), accumulated by `wait_for_turn`
  (the time between two polls goes to the earlier poll's reason) and kept in `_WAITING` so `left_queue` can write it.
  `admitted` gains `io_escape` when true.
- `JobRecord` gains `waits` (dict) and `io_escape` (bool). `report` gains `waits` (per reason: jobs, hours, median
  minutes per job that waited for it), `io_escapes` and `disk_timeouts`.
- `sample` adds `io_some_avg60`, `io_full_avg60` and `disk_home_free_gib` and `disk_home_free_pct`. `samples` prints p50,
  p90 and max of `io_full_avg60`, the minimum free disk, and the share of samples above the configured I/O limit.

## D9 — Calibrating a machine (for its supervisor; nothing private here)

1. Install with every limit at 0 and let the watchdog's `sample` run for at least 48 h of normal use.
2. `heavy-job samples --hours 48`: start `admission_io_full_max_pct` near the p75 of `io_full_avg60` measured while jobs
   ran. That blocks the worst quarter. Set the disk minimum to the larger of a few GiB and the largest job's footprint.
3. After another 48 h, `heavy-job report --hours 48`. If `io-pressure` waits dominate and escapes are frequent, raise
   the limit. If hangs persist with few `io-pressure` waits, lower it.

## D10 — Install without a broken window

- `apply.install` runs its actions in two passes: first every create or update whose destination has a `lib` path
  component, then the rest; sorted order within each pass, removals last as today. Rejected: ordering by the exec bit
  (some modules are `0755`), and staging the whole tree with a final swap (an installer redesign).
- The reverse window (old script, new modules) stays for milliseconds. So `heavy-job`, only when run as `__main__`,
  catches `ImportError` from its module imports, waits `$HEAVY_JOB_IMPORT_RETRY_S` (new, 1 s) and re-execs itself once
  (`$HEAVY_JOB_IMPORT_RETRIED`, new, prevents a loop). A second failure prints one line naming the module and
  «la instalación del toolkit está a medias o rota: vuelve a lanzarlo» and exits 70. `wait` already returns 70 for a
  runner that died without an exit code, which is what a detached runner failing here looks like. When loaded as a
  module (the gate, the tests) it re-raises, and the gate fails open as today.
- Lib-first only moves the window to «old script, new modules», which is harmless while a module change keeps every
  name the previous script imports. So that is a rule for every change of `scripts/lib/heavy_job_*.py`: a name is
  removed or renamed only one release after the script stopped using it. No test enforces it (an open point); the
  rule is written in the docstring of each of those modules (task 8.1).
- Rejected: the guard alone, which hides the cause and still runs a new script on old modules after a retry if the
  install is slow.
