# Design — memory-guard

Marks: **HECHO** (read or run on the reference machine, read-only or with a throwaway probe), **INFERENCIA** (follows
from facts, not observed), **HIPÓTESIS** (to be proven; a task or a later measurement says how). Numbers of the
reference machine are not copied here: the toolkit names no machine.

## Facts

- **HECHO (systemd):** systemd 255. `oomctl dump` lists one memory-pressure monitored cgroup: the user's
  `user@<uid>.service`, with a pressure limit and a duration, and `ManagedOOMMemoryPressure=kill`. The swap monitor is
  empty.
- **HECHO (where the app lives):** the desktop launches the app in `…/user@<uid>.service/app.slice/
  app-com.anthropic.Claude-<pid>.scope` (most of the user's memory) and a small `app-gnome-com.anthropic.Claude-<pid>.scope`.
  Both have `ManagedOOMPreference=none`. Session processes and everything they start without detaching (a
  `heavy-job run`, an emulator through `heavy-job hold`, `pytest`, `npm`) live in the first one.
- **HECHO (who was killed):** the journal of both deaths says systemd-oomd killed processes in the app's scope after the
  user's pressure stayed above its limit for longer than the duration. Each time an emulator and an e2e suite of other
  projects ran inside that scope.
- **HECHO (leaf candidates):** the leaf cgroups under the user's service include the app scopes, the detached
  `heavy-job-<id>.service` units, project services, other app scopes and `session.slice/org.gnome.Shell@*.service`
  (the desktop shell, `ManagedOOMPreference=none`).
- **HECHO (`systemd-run --user --scope`):** probed with a throwaway `sh` command: the command keeps the pid `Popen`
  returned (systemd-run moves itself into the new scope and execs), inherits the fds passed with `pass_fds`, keeps
  the environment, runs in `app.slice/<unit>.scope`, gets the `MemoryHigh=70%` it was given (read back from
  `memory.high`), and its exit code is the command's. When the scope cannot be created (an invalid property), it prints
  one line and exits 1 **without running the command**.
- **HECHO (preference xattr):** a throwaway scope started with `--property=ManagedOOMPreference=avoid` carries the
  extended attribute `user.oomd_avoid="1"` on its cgroup: the user manager conveys the preference.
- **HECHO (the property alone is not enough, follow-up of 2026-12-06; re-checked in the third follow-up):** probed on a
  throwaway scope of systemd 255.4 (started with `systemd-run --user --scope --unit=<own name> sleep 300`, stopped by
  that exact name): `systemctl --user set-property --runtime <unit> ManagedOOMPreference=avoid` on a live unit makes
  `systemctl --user show -p ManagedOOMPreference` say `avoid` but leaves the cgroup WITHOUT `user.oomd_avoid`
  (`getxattr` → `ENODATA`), before and after the call. So a runtime property change does not make the manager write the
  attribute.
- **OBSERVACIÓN (not re-run, not a fact of this design):** the first follow-up reported that `systemctl --user
  daemon-reload` makes the manager write `user.oomd_avoid=1` for a unit whose property says `avoid`, and that
  `set-property … =none` leaves an existing attribute in place until the next `daemon-reload` removes it. How it was
  seen (which scope, which sequence) was not recorded, and neither the independent review nor the third follow-up
  repeated it: `daemon-reload` re-realizes every unit of the user manager, including the app's and the desktop's, so it
  is not run on a probe. Nothing here depends on it being true. Its only use is the reason for setting the runtime
  property next to the attribute (so that, if a reload does re-realize the cgroup, the manager agrees with it rather
  than dropping it); if it is false, that property is harmless and `status` still flags a disagreement.
- **HECHO (the attribute can be written directly):** the cgroup directory of the user's own unit is owned by the user, and
  `setxattr(cgroup, "user.oomd_avoid", "1")` and `removexattr` succeed and read back the same bytes the manager writes
  (`1`). Writing it did not need `daemon-reload`, `sudo` or any other property.
- **HECHO (owner condition):** the unit's cgroup and `user@<uid>.service` have the same owner (the user) on the reference
  machine, which is the condition of the man page for respecting the attribute under that monitored ancestor.
- **HECHO (man page, systemd.resource-control, 255):** for memory-pressure candidates, systemd-oomd respects those
  attributes "if the unit's cgroup is owned by root, or if the unit's cgroup owner, and the owner of the monitored
  ancestor cgroup are the same". The monitored `user@<uid>.service` cgroup and the app scope are both owned by the
  user. `avoid`: oomd "will only select this cgroup if there are no other viable candidates".
- **HECHO (code):** `heavy-job run` starts the command with `subprocess.Popen` as a child of the wrapper, which is a
  child of the session: same cgroup. `run --detach` already runs in its own `systemd --user` unit with `CPUWeight`,
  `MemoryHigh`, `IOWeight` from the `cgroup` config object. `supervisor-lock revive --json` returns every target of
  the pass. Nothing keeps a series of memory measures.

## D1 — Run and hold in their own scope (`scope_launcher`)

`run` starts:

```
systemd-run --user --scope --quiet --collect --unit=heavy-job-run-<job id>.scope \
  --property=CPUWeight=… --property=MemoryHigh=… --property=IOWeight=… \
  -- sh -c 'printf . >&N; exec N>&-; exec "$@"' heavy-job-scope CMD…
```

- The properties are exactly `cgroup_settings()` (one source for detached units and scopes). `KillMode` is not
  passed: the wrapper sweeps the job itself and `reap_job` gets `unit=<scope>` so a process left in the scope is
  swept too (`in_unit` already matches any unit suffix).
- **Telling a failed scope from the job's exit 1:** the parent passes the write end of a pipe; the `sh` shim writes one
  byte and closes it before exec'ing the command (same pid). After `Popen` the wrapper closes its write end and reads:
  a byte means the command started in its scope; EOF without a byte means systemd-run failed before running anything,
  so the wrapper reaps that pid and starts the command as today, with one stderr line. This happens before
  `start_collector`, which assumes no other helper child is alive.
- **Limit on the start signal (review fix 2):** the read of the byte has a limit, `scope_start_timeout_s` (30; 0 =
  none). When it expires the wrapper stops its own `systemd-run` (SIGTERM, then SIGKILL after a short grace, by its pid and
  by the job's mark, through `reap_job`), says so in one line and starts the command once as a plain child, the same path
  as a scope that fails. A byte that arrives at the last instant is still honoured (one more non-blocking read).
- **`hold`** execs in place, so there is no "after". It first runs a throwaway `systemd-run --user --scope --quiet
  --collect <same properties> -- true`; on exit 0 it execs systemd-run with the command (no shim), else it execs the
  command as today. A scope that fails between the probe and the exec exits 1 with systemd-run's line: documented.
- **When:** `scope_launcher()` is `systemd` when the `heavy-job` piece has `scope: true` (default), `systemd-run` is
  on PATH and `$XDG_RUNTIME_DIR/bus` exists (the check `detach_launcher` already uses); `none` otherwise.
  `HEAVY_JOB_SCOPE_LAUNCHER=none|systemd|auto` overrides it (tests: `none` in every sandbox, so the existing suites
  create no real unit here or in the cloud). `HEAVY_JOB_SYSTEMD_RUN` names the binary (tests: a fake that drops its
  options and `exec "$@"` after `--`, keeping the pid like the real one).
- **Not scoped:** the detached runner (it already runs in its own unit; a scope would take the command out of the
  unit and out of its `KillMode=control-group`) and a nested `run` inside a slot (it already runs in the parent's
  scope). There is no new command-line flag: the switch is the config key and the variable.
- **Unit names:** `heavy-job-run-<id>.scope` never matches the detached `heavy-job-<id>.service` (`in_unit` needs the
  exact name with its suffix). No code globs `heavy-job-*` units (searched).
- **INFERENCIA:** with the job out, the app's scope holds only the sessions; the job is a separate oomd candidate.
  This is the precondition for D6, not by itself a change of victim: systemd-oomd picks by reclaim activity, and global
  reclaim scans cgroups roughly in proportion to their size, so a large app scope will **probably still rank first**
  even with the jobs out. `MemoryHigh` at 70 % rarely triggers and does not raise the job's rank. D6 is what changes
  the pick.

## D2 — A job does not outlive its wrapper (`PR_SET_PDEATHSIG`)

Today an attached job dies with the app (same cgroup). In its own scope it would survive the app, keep its slot and
memory, and write to a terminal nobody reads, while the app comes back and sessions are revived. So `run`'s pre-exec
hook also calls `prctl(PR_SET_PDEATHSIG, SIGTERM)`: when the wrapper dies, the command gets SIGTERM.

- **HECHO (kernel ABI):** the flag survives `execve` of a non-setuid program; `systemd-run`, `sh` and the command
  exec in the same pid, so it holds until the command runs. It is set on the child, tied to the wrapper's thread that
  forked it (the main thread).
- **What escapes the flag:** the command's own children do not get the signal (review finding: `sh -c 'sleep 25 &
  wait'`, `kill -9` of the wrapper: `sh` died, `sleep` stayed in the scope with the slot). Solved with a guard.
- **The guard (`_guard`).** The shim starts it inside the scope, as a grandchild nobody waits for (`( eval "exec $1" & )`),
  before `exec`ing the command. It blocks on descriptors with `select`, no loop:
  - `run`: the read end of a pipe whose write end only the wrapper holds. A byte (written after the command ended and
    before the sweep) means leave; end of file means the wrapper died, even by SIGKILL.
  - `hold`: it has no wrapper (it execs), so a pidfd of the nearest ancestor named `claude` (the session), and of the
    command itself to leave once nothing of the job remains (2 s retirement checks only then). Without such an
    ancestor, no guard. Behaviour change worth knowing: a `hold` launched by a script with `nohup setsid` keeps surviving.
  - When the launcher dies it calls `reap_job(job id, state, unit)`: SIGTERM, `reap_grace` seconds, SIGKILL, by mark and
    by the exact unit name, never by the app's cgroup. It then frees the oomd preference if nothing else runs, and writes
    `guard.log`. Its stdio is /dev/null and its own session (`setsid`) so a hangup does not reach it; the slot locks are
    closed (`N>&-` in the shim for the descriptors below 10, then the rest) so it never pins a slot.
  - `sh` (dash) cannot redirect to a descriptor above 9: the start-byte pipe is moved to a single-digit number first.
- **Follow-up (2026-12-06): the wait after the command ended is cheap.** When the command of a `hold` ends and leaves a
  child (a server an emulator keeps), the guard used to scan `/proc` every 2 s until that child ended. Now it reads the
  scope's `cgroup.procs` (one small file; **HECHO**, probed on a throwaway scope: it lists only the guard when alone and
  the child while it lives) and scans only when the guard is alone; the look-ups come further apart (2 s doubling up to
  30 s). Launcher death is still caught by the blocking descriptor, so everything still dies with its launcher at once.
  Outside its own scope (a fake launcher) the file cannot be trusted and the answer is "unknown": it scans, with the same
  backoff. A process that escaped the scope and keeps the mark is found by that scan once the scope is empty.
- **Known limits kept (2026-12-06, review minors 5 and 6; tasks 9.7 and 9.8).** The start cap of `hold` covers only the
  throwaway probe: the real `systemd-run` is exec'd, so a bus that dies in the milliseconds between probe and exec could
  hold the slots, and only a watcher outliving the exec could cap it. A guard killed on purpose before its launcher
  brings back the earlier behaviour (the job outlives its launcher; `status` and `scan` list it as an orphan).
- `--detach` must survive the session: no flag and no guard. Product decision, 2026-12-06: with `pdeathsig` true a job
  dies with the session that launched it, and `--detach` is the way out; documented in the README, the rule and
  `heavy-job --help`.
- Off switch: `pdeathsig: false` in the piece (the old behaviour: no signal and no guard; when the launcher dies, the command and its children keep running).

## D3 — Admission by real pressure (cpu pool only)

Before admitting a compile-and-test job, after the slot and queue rules, `admission_block` gets a third rule,
`pressure`:

- **User pressure:** `some avg10` of `memory.pressure` of the user's service cgroup (the cgroup systemd-oomd watches;
  found from `/proc/self/cgroup` → `/user.slice/user-<uid>.slice/user@<uid>.service`), else `/proc/pressure/memory`.
  `some` is at least `full`, so this is the conservative reading; which line oomd uses is not settled here
  (**HIPÓTESIS**: `full`). Limit `admission_psi_some_max_pct` (default 25: half way to a typical oomd limit; 0 turns
  the rule off).
- **App size:** sum of `memory.current` of the cgroups under the user's service that match `app_scope_globs` (default
  the two app scope patterns), as a percentage of MemTotal. Limit `admission_app_scope_max_pct` (default 0: off). A
  percentage, never a fixed size, so the toolkit holds no machine figure; the operator sets it from the D5 series.
- **Applies even when no other heavy job runs:** pressure from the sessions alone is the risk, and PSI `avg10` falls
  within seconds once stalls stop, so waiting on it does not starve. The memory rule of today (only while another job
  runs) is unchanged.
- **Only the cpu pool:** light jobs (installs, tsc, lint) are small and must not wait behind a pressure window.
- `status` shows the reading and, when it holds the queue, the reason `pressure`/`app-scope` with the numbers;
  `--json` adds `pressure` (`{'psi_some_avg10', 'source', 'app_scope_pct', 'app_scope_kib'}`).
- Tests: `HEAVY_JOB_USER_PRESSURE` (a pressure file) and `HEAVY_JOB_CGROUP_ROOT` (a fake user service cgroup tree).

## D4 — Staggered revival (`memory_gate.py`, three lines in `revival.py`)

- A new module `lib/supervisor/memory_gate.py` reads its two keys raw from the `supervision` piece:
  `revive_max_per_pass` (default 0 = no cap, as today) and `revive_memory_need_pct` (default 3; a negative value or a
  non-number turns the memory gate off).
- **Memory:** before planning, `memory_gate.verdict()` runs `heavy-job memory --need <pct> --json`
  (`$SUPERVISOR_HEAVY_JOB` overrides the binary, as `providers.heavy_job_state` does). WAIT or UNKNOWN → the pass plans
  nothing and prints `HOLD-MEMORY …` (UNKNOWN is never GO, as in `memory-wait-audit`); so does a reading that does not
  answer within 60 s (`$SUPERVISOR_MEMORY_GATE_TIMEOUT`): a thrashing machine is the worst moment to wake anybody.
  heavy-job missing or giving no verdict (not installed, not JSON) → no gate, one note `NOGATE-MEMORY …`: without the
  heavy-jobs module the reviver works as today.
- **Cap:** right after `revive_load()` the pass keeps a deep copy of `revive.json`. After planning,
  `memory_gate.trim(targets, data, before, cap, lines)` keeps the first N targets (the plan's own order: dead, API
  cuts, stalled, paused, unattended, skill), and for the rest restores their entry as it was before the pass (no
  attempt spent, no `planned_at`, no message hash), logs `DEFER` and adds a note. A deferred supervisor is planned
  again next pass with its attempts intact, so a deferral never reaches GIVEUP or the developer.
- Lines in `revival.py`: the import, the gate call next to the usage HOLD, and the trim before the message-hash loop.

## D5 — Memory samples (`heavy-job sample`, `heavy-job samples`)

- `sample` appends one JSON line to `~/.local/state/heavy-job/memory-samples.jsonl` (`$HEAVY_JOB_SAMPLES` overrides):
  `ts`, user `psi_some`/`psi_full` avg10, `mem_total_kib`, `mem_available_kib`, `swap_used_kib`, `app_scope_kib`
  (memory.current), `app_scope_anon_kib` (memory.stat `anon`), `app_scope_swap_kib`, `session_procs` (processes of
  the uid whose name is `claude`) and their RSS, `jobs` (held slots of both pools) and `job_scopes` (live
  `heavy-job-*` scopes and units). Rotation: past `samples_max_lines` (default 5000, about a month at one line per
  10 min) the file moves to `.1` (one generation kept). Exit 0 always: a measure never fails the watchdog.
- **Placement:** an `ExecStart=-…/heavy-job sample` line in the watchdog service, rendered by `services.py` only when
  `scripts/heavy-job` is installed (the `CLOUD_TESTS_SWEEP` pattern). The supervision library is not touched.
- `samples [--hours H] [--json]`: count and span, max/avg of pressure and app size, and a table by number of session
  processes (bucket) with the highest pressure and app size seen, plus "fits": the largest session count whose
  highest pressure stayed under `admission_psi_some_max_pct`.

## D6 — `ManagedOOMPreference=avoid` for the app (`heavy-job oom-avoid`), off by default

- **Evaluation.** With the jobs out (D1), `avoid` on both app scopes is respected (man page and xattr facts above) and
  moves the app behind every other viable candidate. The problem raised before this change ("`avoid` on one scope
  diverts the death to the other; on both, oomd kills small services first without relief, because the memory is in
  the app") changes as follows:
  - while a heavy job runs in its own scope, it is a viable candidate with real memory: **INFERENCIA** it is the one
    killed first, and the pressure goes away with it;
  - while no job runs, the pressure comes from the sessions; `avoid` would make oomd kill project services and, worst,
    the desktop shell (`org.gnome.Shell@*.service`, a candidate with `none`), which ends the graphical session and the
    app with it. So `avoid` must not be left on when no job runs, and the shell gets `avoid` too while it is on.
- **Policy:** `oom_avoid: false` by default. When true, `run`/`hold` call `oom-avoid apply` after the job is in its scope
  and, when it ends, `oom-avoid reset` if no other job RUNS. A job runs when it holds a slot (the id is stamped in the
  slot lock): a detached unit that only waits for its turn has a unit and no slot, holds no memory and does not count
  (`running_jobs()`; review fix 1). `apply` sets
  `systemctl --user set-property --runtime <unit> ManagedOOMPreference=avoid` on every live unit matching
  `oom_avoid_globs` (default: the two app scope patterns and the GNOME shell service). Runtime only: a relaunched app
  has a new scope name, so the next job applies it again; nothing persists across a restart.
- `oom-avoid status` prints, for each matching unit, its preference and whether the xattr is there, the owner check
  of the man page, and the policy. `--dry-run` prints the `systemctl` lines without running them.
- **Follow-up (2026-12-06) — making it effective and telling the truth.** Decision: `apply` sets the runtime property
  (so that a later `daemon-reload` is expected to keep the attribute instead of removing it: see the observation in the
  facts, not re-run) AND writes the attribute on the cgroup itself,
  then reads it back; a unit counts as applied only if the read-back matches. Not `daemon-reload`: it re-realizes every
  user unit, a side effect far wider than one attribute. `reset` sets `none` and removes the attribute, and checks it.
  A failure on a unit is named, the other units are still done, and the command exits 1. `status` reads the attribute
  from the cgroup and says per unit `efectivo: sí/no` and why; "yes" needs the attribute present, readable and the
  owner condition true, and it flags a property that disagrees with the attribute (a reload would drop it). An
  attribute that cannot be read (no xattr support, an error) is "no se pudo leer", never "absent". The `sample` pass
  re-checks, while a job runs and `oom_avoid` is on, each matching unit and applies where the attribute is missing:
  the app takes a new scope name when it is relaunched, and a reload may have dropped it. `HEAVY_JOB_XATTR_FAKE_DIR`
  keeps the attributes in plain files so the double tests do not depend on the filesystem; one real test uses a
  throwaway scope of its own and the real syscalls, and skips where there is no user manager or no attribute support.
  **HIPÓTESIS (still not proven):** that systemd-oomd, under real pressure, honours the directly written attribute
  exactly as it does the one the manager writes. Fact in favour: oomd reads the extended attribute of the candidate
  cgroup, and the bytes are the same; proving it needs real pressure, which is forbidden here.
- **HIPÓTESIS (not proven here):** that systemd-oomd picks the job before the app in a real pressure episode. Proving it
  needs real pressure, which is forbidden; the operator turns it on after review and the D5 series shows the outcome.
- Tests: a fake `systemctl` (`HEAVY_JOB_SYSTEMCTL`) and the fake cgroup tree; the real `set-property` is never called.

### D3b — The wait on pressure says how long it has lasted (review of 2026-12-06)

No cap and no automatic skip: skipping the rule would cancel the guard. The waiter that evaluates the pressure rule
keeps `$HEAVY_JOB_DIR/pressure-wait.json` (`since`, kept while the waits follow each other; `last`, renewed at most
every 10 s) and deletes it when the rule admits a job. `status` shows `admission.pressure_wait` (`since`, `minutes`)
and one line when the rule blocks now and a waiter renewed the record in the last 90 s.

### D4b — The hold has a cap (review of 2026-12-06)

A held pass spends no attempt, so a supervisor held by memory never reached GIVEUP, and the watchdog's alert after
`DEAD_ALERT_GRACE_S` (50 min) told the developer to open the app, which is not the cause. Now: the first held pass
writes `memory-hold.json` (`since`; `last` on each held pass; deleted by a pass that finds GO, the gate off or silent;
a `last` older than 45 min is not current). Held for `revive_memory_hold_max_min` (30; 0 = no cap), a pass lets through
one supervisor despite WAIT (`RELEASE-MEMORY`, the memory cap joins `revive_max_per_pass`: the lower wins), unless the
verdict's `psi.some.avg10` is above `admission_psi_some_max_pct` of the `heavy-job` piece (then `HOLD-MEMORY … the cap does
not apply`). Follow-up (2026-12-06): an UNKNOWN verdict without a reading no longer stays held for ever: past the cap it
also lets one supervisor through per release window (a persistent failure of `heavy-job memory` would otherwise stop every
supervisor). The release is per time window: `memory-release.json` (`at`) is read and written by `trim` inside the `revive.json` lock, so
ten concurrent passes release one supervisor, not one each (`revive_memory_release_window_min`, 10; 0 = per pass; a GO
deletes it). The watchdog asks `memory_gate.held_state()` and, if it answers, its notice says "held for N min, it will wake
by itself, nothing to do"; when the verdict is UNKNOWN it says instead that the memory could not be read and since when
(`unknown_since` in the hold file, kept while the readings keep failing). An exhausted revive keeps the old text.
The system pressure of `memory --json` is what is compared (same source as the verdict), not the user cgroup's.

## D7 — Config, neutral by default

`heavy-job` piece: `scope` true, `pdeathsig` true, `admission_psi_some_max_pct` 25, `admission_app_scope_max_pct` 0,
`app_scope_globs` [two patterns], `samples_max_lines` 5000, `oom_avoid` false, `oom_avoid_globs` [three patterns].
`supervision` piece: `revive_max_per_pass` 0, `revive_memory_need_pct` 3, `revive_memory_hold_max_min` 30. All are percentages, counts or switches;
none names a machine. A wrong value keeps the default (`load_checked`); the two list keys are read raw and checked.

## D8 — Tests

Synthetic only: fake `systemd-run` and `systemctl` scripts in the test's temporary directory, a fake cgroup tree, a
fake pressure file, `HEAVY_JOB_SCOPE_LAUNCHER=none` in every existing heavy-job sandbox. No real unit is created, no
memory pressure is generated, nothing real is killed. At most five test files per command, one command at a time.

Review of 2026-12-06 (point 7): the defaults live in `scripts/toolkit/tests/__init__.py`, which only runs when a test
module is imported through the package; a file started as `python3 path/to/test_x.py` skipped them and could create real
scopes. Each file this change adds or touches now puts the repository root on `sys.path` and imports
`scripts.toolkit.tests` first; the package also sets `HEAVY_JOB_DETACH_LAUNCHER=setsid`. Demonstrated outside the suite
with a marked fake `systemd-run` (0 calls with the import, 34 without) and kept by `LooseScriptProtectionTest`.

## Open hypotheses

- **H1** oomd's pick with D1+D6 on (see D6). Measured only by the D5 series after the operator enables D6.
- **H2** that the app's scope still ranks first with D1 alone (D1, INFERENCIA). Same measurement.
- **H3** whether `some` or `full` is what oomd compares (D3). The admission uses `some`, which is safe either way
  (decision of 2026-12-06: `some` stays; so does `pdeathsig: true` as the default, see D2).
