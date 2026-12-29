# Tasks — app-survives-memory-pressure

References: **R** = requirements of `specs/app-survives-memory-pressure/spec.md`; **D1**–**D13**, facts **F1**–**F12** and
hypotheses **H1**, **H2** of `design.md`.

Rules: one task, one goal, its check before the next. Tests are synthetic (fake `/proc`, cgroup tree, pressure files,
journal, `busctl`, `systemctl`, memory verdicts, throwaway `HOME`); no real unit is created except by the one
real-syscall test, no memory pressure is generated, nothing real is stopped. Locally one test file per check, run as
`~/.claude/scripts/heavy-job run --short --kind tests --label '<file>' -- python3 -m unittest <file>`, one at a time;
the affected tests and the full suite run in the cloud (`cloud-tests request --affected`, task 12.3).

## 0. Feasibility, before any code

- [x] 0.1 **H1 — a live session can be moved and still works.** In a turn the developer began, the parent opens one
  throwaway session titled `scope-probe-1` in a scratch folder outside any project (no lock, no supervision sees it),
  waits for it to answer once, lists its wrapper, CLI and MCP pids, and moves exactly those into a throwaway scope with
  the `StartTransientUnit` call of task 0.3. Then: send it one message that makes it call one MCP tool and one Bash
  command; read `/proc/<pid>/cgroup` of its CLI and of the Bash command's child; after 10 minutes, read them again.
  Archive the session and stop the scope by its exact name. Write what was done and seen to
  `evidence/feasibility.md`. Settles: D2 goes ahead (answers, tools work, processes stay in the scope) or stops here
  (the requirement «A session runs in a scope of its own» is withdrawn and D5 mode `app` with it).
- [x] 0.2 **H2 — what survives an app instance (read-only).** List the processes that live in a `leftover` cgroup today
  (D1 rule, by hand with `/proc`) and their parents; at the next real app death, before `app-relaunch` reaps anything,
  list the session CLIs and MCP servers whose app main is gone. Write it to `evidence/feasibility.md`. Settles nothing
  blocking (D3 reaps either way); it records whether orphans are common.
  Part 1 done on 2026-12-20; part 2 on 2026-12-22, about forty-five minutes after a real oomd kill of the app, with
  nothing reaped in between: no orphan. H2 itself stays a hypothesis (`evidence/feasibility.md`).
- [x] 0.3 **The call and its properties on a throwaway tree.** Start `sh -c 'sleep 300 & sleep 300'` from the test,
  adopt both pids into `claude-session-probe-<epoch>.scope` in `app.slice` with `busctl --user call … StartTransientUnit`
  (`PIDs`, `Slice`, `MemoryHigh`, `CollectMode=inactive-or-failed`), read back `memory.high` and `/proc/<pid>/cgroup`,
  stop the unit by its name and check it is gone. Record the exact argv in `design.md` D2. Check: the real-syscall test
  of task 2.1 reproduces it (run by hand on 2026-12-20, argv in D2, evidence in `evidence/feasibility.md`; the
  reproduction by the test itself is checked in task 2.1).
- [x] 0.4 **UNKNOWN — a cloud machine for oomd under pressure.** Find out whether a cloud runner of this repository has
  a user manager, PSI and `systemd-oomd` (`cloud-tests` recipe, a probe suite that only prints `oomctl dump` and
  `/proc/pressure/memory`). If yes, add a `stress`-like suite that checks oomd picks a session scope before an avoided
  app scope; if no, write that it stays measured by D10 only. No pressure on the laptop in either case.
  - Result (suite `oomd-probe`, `scripts/cloud/oomd-probe.py`, 2026-12-21): the cloud runner has PSI, but no user manager
    and no `systemd-oomd`. So there is no stress suite, and which scope oomd picks stays measured by D10 only.
- [x] 0.5 **The claim window of a resume.** Read `account_switch_resume` in `global/hooks/cross-project-message-gate`
  and the claim helpers of `global/scripts/account-switch` (`claim_problem`, `holds_claim`, `CLAIM_WINDOW`); write in
  `design.md` D7 which field the renewal moves and which check reads it. Check: the note names functions that exist.

## 1. The app's cgroups by process (D1, R «The app's cgroups are found by its processes»)

- [x] 1.1 `app_cgroups(root, proc_root)` in `global/scripts/heavy-job` (roles `main`, `helpers`, `leftover`), config
  `app_process_names`; `app_scope_usage()` sums `main` and `helpers`; `status --json` and `samples` show `leftover`.
  Check: new `scripts/toolkit/tests/pieces/test_heavy_job_app_cgroups.py` passes (relaunch launcher scope, dock scope
  with another desktop id, leftover, an older glob-matched scope holding processes that started before the live main,
  a glob-matched cgroup with nothing readable inside staying `main`, nothing found).
- [x] 1.2 `heavy-job scan` lists the processes of a `leftover` cgroup with their pids and cgroup and without a kill line
  (they may be a server another session uses; the line says so); `oom-avoid status` names an app process in a cgroup no
  glob matches.
  Check: `test_heavy_job_orphans.py` and `test_heavy_job_oom_avoid.py` pass with the new cases.

## 2. Sessions in their own scopes (D2, D3, D4)

- [x] 2.1 `heavy-job session-scope --pid P --session ID` (walk to the CLI, include the wrapper, collect descendants,
  `StartTransientUnit` through `$HEAVY_JOB_BUSCTL`, record in `session-scopes.json`, fail open), `--list [--json]`;
  config `session_scopes`, `session_process_names`, `session_memory_high`.
  Check: new `test_heavy_job_session_scope.py` passes (moved with MCP children, idempotent, off, not in the app,
  refused, timeout, ceiling set, wrong ceiling), including the real-syscall test on a throwaway `sleep` tree.
- [x] 2.2 New hook `global/hooks/session-scope` (calls 2.1 with a 5 s timeout, prints nothing, exits 0), registered in
  `global/settings/hooks.heavy-jobs.json` (`SessionStart`, `startup|resume|clear|compact`), contract
  `global/contracts/session-scope.yaml`, file listed in `global/modules/heavy-jobs.yaml`.
  Check: `python3 scripts/validate-toolkit.py` passes (hook has a contract, file has one module).
- [x] 2.3 `heavy-job session-scope --reap` (stop by exact unit name the recorded scopes of a dead app instance, forget
  those whose CLI is gone); `sample` calls it.
  Check: the reap cases of `test_heavy_job_session_scope.py` pass (dead instance reaped, live instance kept, unrecorded
  unit never stopped).

## 3. The permanent preference, conditional (D5)

- [x] 3.1 `oom_avoid_mode` (`jobs` | `app`) in `global/scripts/heavy-job`: `oom_reconcile()` applies to `main`,
  `helpers` and the shell only while no session process is inside them, removes an earlier mode-`app` avoid otherwise;
  `oom-avoid apply --app-only`; `status --json` `mode`, `effective_mode`, `blocked_by`.
  Check: new `test_heavy_job_oom_mode.py` passes (protected with sessions out, blocked with one inside, `jobs`
  unchanged), and `test_heavy_job_oom_avoid.py` still passes.

## 4. The cold-wake budget (D6)

- [x] 4.1 `heavy-job wake-admit` and `heavy-job wakes` (ledger `wakes.json` under `flock`, window, warm-up, `need ×
  in flight`, grant reuse, cool-down read from `app-relaunch` state), config `wake_budget`.
  Check: new `test_heavy_job_wake_budget.py` passes (burst capped, warm-up counted, retry not spent twice, cool-down,
  off writes nothing, UNKNOWN never grants, concurrent calls under the lock grant at most the window).

## 5. Account switch (D7)

- [x] 5.1 `admit_resume()` adds the budget on every plan (supervisors first, reason «memoria»); `mine --wait S` renews
  the claim while rows wait for memory, by writing `claim_renewed_at` (never `claimed_at`: `claim_problem()`,
  `live_claim()` and `claim()` read `max(claimed_at, claim_renewed_at or 0)`, `audit_resumed()` keeps `claimed_at`); `steps()` text; `audit` ignores rows deferred by memory; `remote-next` asks the
  budget when it is on.
  Check: `scripts/toolkit/tests/pieces/test_account_switch.py` passes with the new cases (large plan in waves, next
  wave from `mine`, budget off unchanged).
- [x] 5.2 `account_switch_resume` in `global/hooks/cross-project-message-gate` reads `max(claimed_at, claim_renewed_at or 0)` (task 0.5),
  bounded by `account_switch_ttl_s`.
  Check: `test_cross_project_message_gate.py` passes with «a deferred row is never lost».
- [x] 5.3 `account-switch` writes `admission.memory: true` in the switch event when the budget is on; the cold-start
  hold of `global/hooks/fallback-gate` (`cold_start_stopped_task_decision`) applies on every plan while it is set.
  Check: `test_fallback_mode.py` passes with a large-plan switch whose unadmitted session's stopped-task notification
  is held, and the budget-off case unchanged.
- [x] 5.4 `global/rules/cambio-de-cuenta.md`: one bullet on the memory admission of the resume (waves, «aplazada:
  memoria», nothing dropped). Check: `python3 scripts/validate-toolkit.py` passes.

- [x] 5.5 Keep the cold-start hold of `fallback-gate` while the row is in `admission.memory_deferred`, until the budget
  grants it or `account_switch_ttl_s` ends, instead of ending it at `cold_start_min` (known limit of D7).
  Check: `test_fallback_mode.py` with a held notice past `cold_start_min` that stays held while the row is deferred and
  is let through once it leaves `memory_deferred`.

## 6. End of a fallback episode (D7)

- [x] 6.1 New `global/scripts/lib/supervisor/wake_budget.py` (client of `heavy-job wake-admit`, absent heavy-job =
  granted; not the existing `wakes.py`, which is the watcher's journal)
  and `supervisor-lock wake-next --project DIR [--wait S] [--json]` in `cli.py` (held sessions of the ended episode from
  `held-<episode>.jsonl`, live ones settled).
  Check: new `test_supervisor_wake_next.py` passes (one by one across windows, live one skipped, `NONE`, budget off
  hands out all).
- [x] 6.2 The watcher in `watch.py` asks the budget before `FALLBACK_END` and stays armed on `WAIT` (also for a project
  that leaves by override).
  Check: the `FALLBACK_END` tests of `test_supervisor_lock.py` pass, with the new staggered case.
- [x] 6.3 Skill references: `global/skills/supervisa-sesiones/reference/modo-reserva.md` («Salir», step 3: loop
  `wake-next` until `NONE`), the `FALLBACK_END` row of `vigilancia.md`, the entry in `cambios.md`.
  Check: `python3 scripts/validate-toolkit.py` passes.

## 7. Revival and Remote Control (D7)

- [x] 7.1 `revival.py` and `rc.py` submit their planned targets to the budget after the memory gate and cap; a target
  not granted is deferred as `memory_gate.trim` does.
  Check: `test_supervisor_memory_gate.py` passes with «after a relaunch the supervisors come back in turns», and
  `test_remote_control_always.py` still passes.

## 8. The gate at the sender (D8)

- [x] 8.1 Cold-wake rule in `global/hooks/cross-project-message-gate` (after the existing verdicts; cold only for a
  recipient `resolve()` finds as a local app session with no live pid; warm recipient, subagent, teammate, remote peer,
  developer's turn, budget off and no heavy-job not gated); contract probes in
  `global/contracts/cross-project-message-gate.yaml`.
  Check: `test_cross_project_message_gate.py` passes (ungranted cold refused, granted allowed, warm not gated,
  subagent follow-up not gated, developer's turn not gated, off unchanged).

## 9. The kill is recorded and shown (D9, D10)

- [x] 9.1 `app-relaunch`: `app_units` while alive; on `MISSING`, the journal read (`$APP_RELAUNCH_JOURNALCTL`), `deaths`,
  trail line, one notification per oomd death (`notify_oomd_title`, `notify_oomd_text` in
  `global/config/app-relaunch.json`), `status [--json]`; the record on the first sighting of an outage, `back_at` and
  `back_by` when the app returns; after the app returns, `oom-avoid apply --app-only` only in mode `app` and
  `session-scope --reap` only with `session_scopes` true, each tolerating a missing subcommand (trail line
  `AFTER-RETURN … not available or failed`). Contract probes in `global/contracts/app-relaunch.yaml`.
  Left for the blocks that build them: 3.1 gives `oom-avoid apply --app-only` its behaviour and 2.3 does the same for
  `session-scope --reap`; when they land, their tests also check that `app-relaunch` really calls them in their mode.
  Check: `test_app_relaunch.py` passes (oomd recognised, count wording, no line no guess, journal failing, dry run
  writes nothing, no second notification).
- [x] 9.2 `heavy-job sample` stores `oomd_kills` with their kind; `samples` sums them per day and kind.
  Check: `test_heavy_job_samples.py` passes with «a session and a job killed».
- [x] 9.3 `revival.revive_text` and the dead-supervisor notice of `watchdog.py` name an oomd death younger than one hour.
  Check: the revive and watchdog tests of `test_supervisor_lock.py` pass with the new sentence.
- [x] 9.4 `reports.collect` adds the deaths since the previous slot to the snapshot; `report_render._section_queue`
  prints one plain line per death.
  Check: `test_supervisor_reports.py` passes with «the report says it in words» and its plain-words lint.

## 10. Container starts (D11)

- [x] 10.1 Class `stack` in `global/scripts/lib/heavy_job_classifier.py`; `heavy-job-gate` denies a bare stack start
  with the wrapped form when `stack_admission` is on; kind `stack` in the light pool waits for `stack_need_pct`.
  Check: `test_heavy_job_gate.py` passes (stack denied with the form, one-shot and dry run not stacks, off unchanged),
  and `test_heavy_job_memory.py` still passes.

## 11. Config and docs (D12)

- [x] 11.1 `global/config/heavy-job.json` and `global/config/app-relaunch.json` with every new key at its neutral
  default; `load_checked` validation in the scripts.
  Check: «the defaults change nothing»: the existing heavy-job, account-switch, supervisor-lock, app-relaunch and
  message-gate test files pass unchanged (run in the cloud, task 12.3).
- [x] 11.2 `global/rules/trabajos-pesados.md` (session scopes, budget, stack start: one line each), the notes of
  `global/modules/heavy-jobs.yaml` and `supervision.yaml`, `piezas-opcionales.md` and `cambios.md` of the supervision
  skill, `README.md` (module rows). Check: `python3 scripts/validate-toolkit.py` passes.

## 12. Gates before merging

- [x] 12.1 `openspec validate app-survives-memory-pressure --strict` passes.
- [x] 12.2 `python3 -m unittest scripts/test_validate_toolkit.py`, `python3 scripts/validate-toolkit.py` and
  `python3 scripts/privacy-check.py --staged --require-private` pass.
- [x] 12.3 `cloud-tests request --affected --ref <pushed branch>` green, cited with `cloud-tests result <run>`; the
  `full` suite too, since `global/` and a new hook are touched (`--suite full --why "new hook and global pieces"`).
  Full suite `20261222-182738-0c96`, on the merged tree: 6743 tests, 0 failures. It contains every test the affected run would pick.
- [x] 12.4 `python3 -m scripts.toolkit.behavior_check check --base origin/main` green on the machine.

## 13. After the owner turns the options on (prod-verify)

- [x] 13.1 [prod-verify] With `session_scopes` on: every new session appears in `heavy-job session-scope --list` and
  `oom-avoid status` shows mode `app` effective (no session inside the app's cgroups).
  Seen on 2026-12-22: 11 live sessions, each in its own scope; `heavy-job oom-avoid status` reports app mode effective.
- [ ] 13.2 [prod-verify] The next account switch: `mine` hands out waves, `heavy-job wakes` shows the grants, and
  `account-switch audit` reports no difference other than «aplazada: memoria» rows that are later sent.
- [ ] 13.3 [prod-verify] The next end of a fallback episode: the `FALLBACK_END` signals of the projects are spread in
  time, and the held sessions are woken through `wake-next`.
- [x] 13.4 [prod-verify] One week of `heavy-job samples`: oomd kills per kind. Done when no kill of kind `app` is seen,
  or, if one is, its cause is written in `design.md` as a new fact.
  Read on 2026-12-29 (168 h): app 5, browser or other 9, session 3, job 2. Causes in `design.md` F13: one before the
  options were on (inferred), four with the user bus broken by a second user manager (proven).
