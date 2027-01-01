# Tasks — memory-guard

Rules: one task, one goal, its check before the next. Tests are synthetic (fake `systemd-run`, `systemctl`, cgroup tree
and pressure files in a temporary HOME); no real unit is created, no memory pressure is generated, nothing real is
killed. Locally at most five test files per command and one test command at a time, each preceded by
`heavy-job memory --need 3` (WAIT: no tests). The full suite runs in the cloud, not here.

## 1. Spec

- [x] 1.1 Write proposal, design (HECHO / INFERENCIA / HIPÓTESIS), spec and tasks.
      Check: `openspec validate memory-guard --strict` passes.

## 2. Jobs out of the app's scope (D1, D2)

- [x] 2.1 `scope_launcher()`, the `sh` shim with its pipe, the fallback, `reap_job(unit=<scope>)`; `hold` probe and
      exec; config `scope`; `HEAVY_JOB_SCOPE_LAUNCHER`, `HEAVY_JOB_SYSTEMD_RUN`; `none` in every heavy-job test sandbox.
      Check: `test_heavy_job_scope.py` (scoped run, exit code, output, mark, fallback, hold, detached and nested not
      scoped, switched off) passes, and `test_heavy_job.py` still passes.
- [x] 2.2 `PR_SET_PDEATHSIG` in `run`'s pre-exec hook; config `pdeathsig`.
      Check: the wrapper-killed and switched-off tests pass.

## 3. Admission by pressure (D3)

- [x] 3.1 Read the user service cgroup pressure and the app scopes' size (`HEAVY_JOB_USER_PRESSURE`,
      `HEAVY_JOB_CGROUP_ROOT`); `pressure` rule in the cpu pool's admission; `status` and `--json`; config keys.
      Check: `test_heavy_job_pressure.py` passes, and `test_heavy_job.py` and `test_heavy_job_memory.py` still pass.

## 4. Staggered revival (D4)

- [x] 4.1 `lib/supervisor/memory_gate.py` (verdict, trim with restore), three lines in `revival.py`, keys in
      `supervision.json`.
      Check: `test_supervisor_memory_gate.py` passes, and the revive tests of `test_supervisor_lock` still pass.

## 5. Memory samples (D5)

- [x] 5.1 `heavy-job sample` and `heavy-job samples`; rotation; config `samples_max_lines`.
      Check: `test_heavy_job_samples.py` passes.
- [x] 5.2 Optional `ExecStart=-` line in the watchdog service through `services.py`.
      Check: the services test for the watchdog render passes.

## 6. oomd preference (D6)

- [x] 6.1 `heavy-job oom-avoid status|apply|reset [--dry-run]`, the hooks in `run`/`hold`, config `oom_avoid`,
      `oom_avoid_globs`; `HEAVY_JOB_SYSTEMCTL`.
      Check: `test_heavy_job_oom_avoid.py` passes.

## 7. Docs, contract and gates

- [x] 7.1 Docstring of heavy-job, `global/rules/trabajos-pesados.md`, `piezas-opcionales.md`, a `cambios.md` entry,
      README module row, contract probes for `sample`, `samples` and `oom-avoid status`.
      Check: `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py` pass;
      `supervisor-lock skill-lint` does not get worse.
- [x] 7.2 Merge `origin/develop`, privacy check of the range, `openspec validate memory-guard --strict`.
      Check: all pass; the branch is pushed and the PR is a draft against `develop`.
- [x] 7.3 Full suite in the cloud and independent review: green in the cloud for the integrated commit, and the
      independent review found it fit.

## 8. Fixes from the independent review

- [x] 8.1 The oomd preference counts only jobs that run (a slot held), not detached units waiting for their turn.
      Check: `test_heavy_job_oom_avoid.py` (queued units present: the preference is reset).
- [x] 8.2 A limit on the scope start signal (`scope_start_timeout_s`): a hung `systemd-run` is stopped by its pid and the
      command runs once without a scope; `hold` limits its probe the same way.
      Check: `test_heavy_job_scope.py` (hung `systemd-run`, bad and zero values, hung probe).
- [x] 8.3 The job dies whole with its launcher (`_guard`, `run` pipe, `hold` pidfd of the session), slot freed;
      `--detach` has no guard; `pdeathsig: false` keeps the old behaviour; documented.
      Check: `GuardTest` in `test_heavy_job_scope.py` passes (wrapper killed with a child, normal end leaves no guard
      nor complaint, switched off, detached, `hold` and its session, `hold` outside a session). Real probe outside the
      suite: `sh -c 'sleep 25 & wait'`, `kill -9` of the launcher started by hand: `sleep` dead in 0.1 s, scope inactive,
      next `--no-wait` gets the slot.
- [x] 8.4 A hold by memory has a cap (`revive_memory_hold_max_min`) and the watchdog's notice names the cause.
      Check: `HoldCapTest` and `HoldNoticeTest` in `test_supervisor_memory_gate.py` pass.
- [x] 8.5 The wait on pressure says for how many minutes it has lasted (`status` and `--json`), with no cap.
      Check: `PressureWaitTest` in `test_heavy_job_pressure.py` passes.
- [x] 8.6 Decided and documented: `some` stays; `pdeathsig` true stays as the default; a job dies with the session that
      launched it and `--detach` survives (contract probe, rule, README, `heavy-job --help`).
      Check: `DocumentedTest` in `test_heavy_job_scope.py` passes.
- [x] 8.7 The test files of this change protect themselves when started as scripts.
      Check: `LooseScriptProtectionTest` in `test_heavy_job_scope.py` passes (static order of the imports, the package
      defaults, and a loose run of `test_heavy_job_orphans.py` with a marked fake `systemd-run` that is never called).

## 9. Follow-up after the second review (2026-12-06)

One item, one commit, its test; the test fails without the change (checked by undoing it once).

- [x] 9.1 `oom-avoid` is effective and honest: `apply` writes the cgroup attribute and reads it back, `reset` removes it
      and checks it, `status` reports property, attribute and `efectivo: sí/no` per unit, the `sample` pass re-checks
      while a job runs. Facts and the open hypothesis in design D6.
      Check: `test_heavy_job_oom_avoid.py` (`OomEffectTest`, `OomReconcileTest`, and `RealScopeTest` on a throwaway scope).
- [x] 9.2 An UNKNOWN memory reading no longer holds the revive for ever: past the cap one supervisor per pass goes
      through, and the watchdog notice says the memory could not be read and since when (not "nothing to do").
      Check: `HoldCapTest` and `HoldNoticeTest` in `test_supervisor_memory_gate.py`.
- [x] 9.3 The memory cap releases one supervisor per time window (`revive_memory_release_window_min`), not per pass.
      Check: `HoldCapTest` in `test_supervisor_memory_gate.py` (ten concurrent `revive --json` wake exactly one; window
      0 keeps the old behaviour; a GO forgets the release).
- [x] 9.4 The texts about `pdeathsig: false` say what happens: nothing is stopped when the launcher dies, the command and
      its children keep running (the docstring, the rule, the spec and the design said the command still got SIGTERM).
      Check: `DocumentedTest` in `test_heavy_job_scope.py`.
- [x] 9.5 The guard of a `hold` waits cheaply once the command ended and left a child alive: one small file per look-up,
      look-ups further apart each time, a scan only when the scope is empty. Everything still dies with its launcher.
      Check: `GuardIdleTest` in `test_heavy_job_scope.py` (growing gaps, one scan only after the scope emptied) and
      `GuardTest` (unchanged behaviour); real probe of `job_cgroup_busy` on a throwaway scope.
- [x] 9.6 `QueueTest.test_waiters_start_in_arrival_order` no longer races: the waiters take weight 2 on a pool of 2, so
      they run one at a time and the lines they append show the order they were let in (with weight 1, w1 and w2 start
      together and their `echo`s raced; hypothesis from reading the test, the flake itself was not reproduced; the
      assertion is unchanged). Check: `python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job.QueueTest`.
- [x] ~~9.7 DEFERRED, minor 5 (a `hold`'s start cap covers only the probe scope): the real `systemd-run` is exec'd, so
      nothing is left to time it out. A cap needs a watcher process that outlives the exec and kills the held process
      when the shim's byte never arrives, with its own tests against a `systemd-run` that answers the probe and hangs the
      second call. That is a new process in a delicate path for a window of milliseconds between probe and exec; it
      deserves its own change.~~
      *(Not done, by decision of 2027-01-01: a window of milliseconds that nobody has reported in real use, not worth a new process in that path.)*
- [x] ~~9.8 DEFERRED, minor 6 (the guard killed before its launcher brings back the old behaviour): protecting the guard
      needs a guard of the guard, which only moves the same question one step. `heavy-job status` and `scan` already list
      what a dead runner leaves as orphans with its `kill <PID>`. Left as a documented limit.~~
      *(Not done, by decision of 2027-01-01: a documented limit that nobody has reported in real use.)*

## 10. Follow-up after the independent review of the follow-up (2026-12-06)

One item, one commit, its test; the test fails without the change (checked by undoing it once).

- [x] 10.1 The preference is never left on without jobs: the periodic pass leaves the mark (`oom-avoid.json`) when it
      applies avoid itself, so the pass that follows takes it off once no job runs (case: `oom_avoid` switched on
      while a `hold` already runs). Check: `OomReconcileTest.test_switching_on_while_a_job_runs_leaves_nothing_on_once_it_ends`
      in `test_heavy_job_oom_avoid.py`.
- [x] 10.2 `oom-avoid apply` exits 1 when no unit matches (it protected nothing); `reset` and `apply --dry-run` still
      exit 0. Check: `OomCommandTest.test_apply_that_matches_no_unit_fails_and_reset_does_not`.
- [x] 10.3 `oom-avoid status` says what `efectivo: sí` rests on (the attribute and its owner were read) and what it does
      not (that oomd respects it under pressure). Check: `OomEffectTest.test_status_says_effective_only_after_reading_the_attribute`
      and `test_status_does_not_describe_what_was_checked_when_nothing_is_effective`.
- [x] 10.4 The texts that said "one per pass" say "one per `revive_memory_release_window_min` window" (watchdog notice,
      `memory_gate.py` docstring, the spec scenarios and the design). Check: `HoldNoticeTest` in
      `test_supervisor_memory_gate.py` (the notice says `cada 10 min`, and `por pasada` only with a window of 0).
- [x] 10.5 When `memory-release.json` cannot be written the notes of `revive --json` say so (`NOWINDOW-MEMORY`): the cap
      is back to one supervisor per pass. Check: `HoldCapTest.test_an_unwritable_release_record_is_said_in_the_notes`.
- [x] 10.6 Two mutations of the review no longer survive: `oom_apply_unit` without the read-back, and `xattr_read` taking
      any error for "absent". Check: `OomModuleTest` in `test_heavy_job_oom_avoid.py` (a write that leaves nothing is not
      applied, a remove that leaves it is not reset, and the real `xattr_read` is run with `os.getxattr` failing with
      each errno).
- [x] 10.7 `oom-avoid --help` and the docstring say that with `oom_avoid` off the periodic pass undoes a hand `apply` once
      no job runs. Check: `OomCommandTest.test_the_help_says_that_the_periodic_pass_undoes_a_hand_apply_when_the_policy_is_off`
      and `test_with_the_policy_off_the_next_pass_without_jobs_undoes_a_hand_apply` (the behaviour the help describes).
- [x] 10.8 The design no longer gives as fact that `daemon-reload` writes and removes the attribute: it is an observation
      that was not re-run (a reload re-realizes every unit of the user manager). What was re-checked on a throwaway scope:
      `set-property --runtime` alone leaves the cgroup without the attribute, and a direct `setxattr`/`removexattr`
      works. Check: design D6 facts; `RealScopeTest` still exercises the direct write.

## 11. Follow-up after the independent review of the retouch (2026-12-06)

One item, one commit, its test; the test fails without the change (checked by undoing it once).

- [x] 11.1 `oom-avoid status --json` carries what the text says under `efectivo: sí` (`scope`: `checked`, `not_checked`,
      `shown`). Check: `OomEffectTest` (`test_status_json_carries_what_was_and_was_not_checked`,
      `test_status_json_says_the_note_is_not_shown_when_nothing_is_effective`).

