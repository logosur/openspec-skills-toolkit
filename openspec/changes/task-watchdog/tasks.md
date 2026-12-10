# Tasks — task-watchdog

Requirement references: **WW** = `specs/session-wait-watchdog/spec.md`, **QF** = `specs/machine-queue-fairness/spec.md`,
**WE** = `specs/supervisor-wake-economy/spec.md`, **WC** = `specs/watch-duty-coverage/spec.md`. Decisions: **D1**–**D18**
in `design.md`. Evidence: `evidence/diagnosis.md`.

Rules for every task:
- One goal per task, with its own check, run before the next task starts. One implementing agent works through a
  section in order; do not launch one agent per task.
- Tests run only in a temporary `HOME`, with a synthetic `/proc` (`SUPERVISOR_PROC_ROOT`, `HEAVY_JOB_PROC_ROOT`), a fake
  detached store (`HEAVY_JOB_DETACHED_DIR`) and fake `heavy-job` / `cloud-tests` (`SUPERVISOR_HEAVY_JOB`,
  `CLOUD_TESTS_BIN`). Run only the touched test files locally; the whole suite is the `full` cloud suite.
- Never copy a figure, id, name or path of the evidence into code, defaults or tests.
- Nothing stops or re-queues a job unless the yield is on (D13); the supervisor never kills another session's process.

## 0. Hypotheses (settle before the code that depends on them)

- [x] 0.1 H1: time one `waits.snapshot` (cmdline, stat, fd of the current uid) on a machine with at least 40 live
  sessions, ten times. Check: the median is under 500 ms; if not, the poll reads `fd` only for waits with a file target
  and the result is noted in `design.md` F-table.
- [x] 0.2 H2: in a scratch session, start a background `sleep 600`, kill it by pid from the same session and from a
  second shell. Check: write down whether the harness delivers a completion to the session in each case; if it does not,
  the D5 text tells the session to use `TaskStop` instead of `kill`.
- [x] 0.3 H3: find a read-only way to get a cloud run's state (`cloud-tests status`, the ledger file, `poll` output).
  Check: a documented command or file that answers `queued|sent|done|expired|superseded` without launching or moving
  anything; `JOB_DONE` and the `--run` checks of `queue-exit`/`slot-decision` use it. If none exists, add
  `cloud-tests state RUN --json` in the heavy-jobs module first, with its own test.

## 1. Waits detector (WW: every session is read; one class; bounds; developer waits)

- [x] 1.1 `waits.snapshot(proc_root)` and `session_waits(project, rows, snap, now)`: Bash-tool commands (D2) under each
  live CLI process of the census rows, watcher and `heavy-job run|hold` excluded. Check: tests «a child's background
  loop is found», «a subagent's command counts», «the watcher itself is not a wait», «a heavy job is not a wait», «a
  process of another project is ignored».
- [x] 1.2 Bound parsing (D4). Check: tests «unbounded loop past the limit», «five-day timeout», «heavy-job wait without a
  timeout», plus counted `for` loops and the `cloud-tests` defaults.
- [x] 1.3 Target resolution (D4): detached job id, pid forms, `pgrep -f` with self-exclusion, file forms, same-command
  variables. Check: one unit test per form, and an unresolved form gives `UNKNOWN_TARGET`.
- [x] 1.4 `classify` with the D3 precedence and its proof text. Check: tests «job already ended», «pid gone»,
  «pgrep finds its own loop», «output can no longer change», «output still written», «bounded live job», «queued job».
- [x] 1.5 Developer paths (D6): XDG tokens resolved with `xdg-user-dir`, fallback folders, config list. Check: test
  «a file expected in the download folder» with `XDG_DOWNLOAD_DIR` pointing into the temporary `HOME`.

## 2. Signal, command and escalation (WW: signalled with escalation; exact text)

- [x] 2.1 Watcher poll every `waits_poll_s`, cache `<home>/waits/<key>.json`, `DEADWAIT` via `announce_once` with
  steps, quiet when paused or in fallback; add `DEADWAIT` to `GUARD_EVENTS`. Check: tests «first announcement»,
  «escalation», «not repeated inside the interval», «paused project».
- [x] 2.2 `supervisor-lock waits` (`--json`, `--session`, `--text`, `--sent … --pid … --delivery`), `driven` from
  `presence_min`. Check: tests «text for a child», «recording the delivery», «a session the developer drives».
- [x] 2.3 `wait-closer` and `closable`: dead waits are not work, `STUCK` category, `CLOSABLE <id> deadwait` (D10). Check:
  tests «stuck child», «finished child with a leftover loop», «a live wait is still work», and the existing closable
  tests still pass.

## 3. Turn-end gates (WW: supervisor gate; supervised session gate)

- [x] 3.1 `waits.stop_block(owner, local)` after `cut_block` in the owner's chain, bounded per `(pid, step)`. Check:
  tests «unattended dead wait», «attended», «bounded», «the supervisor's own dead wait».
- [x] 3.2 `waits.own_stop_block(payload)` in the supervised, questions and closer Stop paths, own subtree only, once per
  `(pid, class)`. Check: tests «a child ends its turn with a dead loop», «once per wait and class», «a legitimate wait
  does not block»; the hook still answers within its 4 s budget in a test with 2 000 synthetic processes.

## 4. Launch gate (WW: born bounded; never-ending and hand-made polls; developer waits; fail open)

- [x] 4.1 `global/hooks/wait-gate` (PreToolUse on `Bash|mcp__.*__run_in_terminal`, background and terminal only),
  shared parsing with `waits.py`, deny log. Check: tests «the harness's usual until loop», «same loop with a bound»,
  «foreground», «canonical wait without a timeout», «eight-hour bound», «watcher is exempt».
- [x] 4.2 Self-matching `pgrep -f`/`pkill -f`, hand-made polls of detached ids and cloud runs, developer paths. Check:
  tests «self-matching pgrep», «hand-made poll of a detached job», «waiting for a download».
- [x] 4.3 Fail open, `wait_gate_enabled`. Check: tests «unparseable input», «turned off».
- [x] 4.4 Wiring: line in `global/settings/hooks.supervision.json`, file in `global/modules/supervision.yaml`, contract
  `global/contracts/wait-gate.yaml` with probes (bounded passes, unbounded background denied, foreground passes,
  corrupt config still works, bad stdin passes). Check: `python3 scripts/validate-toolkit.py` exits 0.

## 5. Vitals (QF: vitals from the tree; liveness checks read them)

- [x] 5.1 `heavy-job status` vitals with the stored sample in the state dir, 1 s fallback, text line. Check: tests
  «idle parent, busy child», «nothing moves», «unreadable tree».
- [x] 5.2 `machine_queue` copies the vitals into holder descriptions; the «(SU PROCESO NO EXISTE)» check stays as a
  separate fact. Check: test «SLOTHELD carries the tree figures».

## 6. Stalled queue and slot holder (QF: streaks; way out; holder answers; WE: ALLIDLE)

- [x] 6.1 Repository streaks from the git common dir of each job's `cwd`, gaps of `streak_gap_s`, state per pool in the
  supervisor home. Check: tests «two worktrees, one repository», «a gap breaks it».
- [x] 6.2 `QUEUESTALL` and `supervisor-lock queue-exit` with its checks and renewal; `holder paused|unsupervised`.
  Check: tests «one hour in the queue», «cloud way out without a run», «a reason too short», «park, then expiry», «holder without a
  supervisor».
- [x] 6.3 `queue_block` in the owner's Stop chain. Check: tests «missing record», «recorded».
- [x] 6.4 `SLOTHELD` fields, `supervisor-lock slot-decision`, `slot_block`. Check: tests «twelve hours holding both
  slots», «holding one slot of two», «stalled holder», «yield refused for a non-resumable job», «decision forms
  are checked».
- [x] 6.5 `ALLIDLE` masking bounded by `queued_exit_after_min` and the exit record. Check: the five scenarios of WE, and
  the existing wake-economy tests still pass.

## 7. Checkpoint yield (QF: arrival order kept; resumable jobs yield)

- [x] 7.1 `run --detach --resumable`, `HEAVY_JOB_YIELD_FILE`, usage error without `--detach`. Check: test «attached
  resumable».
- [x] 7.2 Yield request at the streak cap with waiters, exit 78 handling in the runner, new ticket at the tail with the
  same id, `yield-late` after the grace. Check: tests «off by default», «yield and re-queue», «late yield is not
  forced», «the yielded job goes to the tail», «admission still applies to the head».

## 8. Configuration (WW and QF: settings with stated defaults)

- [x] 8.1 Keys of D17 in `global/config/supervision.json` and `global/config/heavy-job.json`, read through `settings.py`
  and heavy-job's loader with fallback and one stderr line; `wait_max_bound_min` as a *concede* key of the project
  override. Check: tests «defaults», «wrong value», «unapproved project bound», «wrong yield value»; `project-override keys` lists
  the new key with its class.

## 9. Skill, rule and coverage lint (WC; D16, D18)

- [x] 9.1 `watch.SIGNALS` and the two lint checks in `lint.py`. Check: tests «a documented signal nobody emits», «an
  emitted signal nobody documents», «empty detector cell», «text-only rows are counted».
- [x] 9.2 `reference/vigilancia.md`: rows `DEADWAIT` and `QUEUESTALL`, new `SLOTHELD` fields and remedies (`waits --text`,
  `--sent`, `queue-exit`, `slot-decision`), the status-report example with vitals, the `Detector` column of «Plazos»
  (text-only rows of `evidence/diagnosis.md` marked `ninguno (solo texto)`). `reference/cambios.md`: one entry (run
  `waits` once, send its texts, record pending queue exits and slot decisions). `global/rules/trabajos-pesados.md`: one
  line. `SKILL.md` untouched. Check: tests «the shipped skill», «background commands are covered», «the skill example»;
  a piece test runs `skill-lint` on the repository's skill and passes; `wc -c` of `SKILL.md` unchanged.

## Review fixes (independent review, NO APTO)

Each point has a test that fails without its fix (checked once by undoing the fix, noted per point) and a commit.

- [x] R1 B1: each stage of a compound command is judged as a wait (`;`, `&&`, `||`, pipes, loop bodies, `bash -c`; path,
  `env`, `nice`, `exec`, `command` in front; passive filters and report stages are not work). Commit `a506ad4`. Tests:
  `test_wait_gate` `StagesTest`, `test_supervisor_waits` stage and `compound` tests. Failed before the fix.
- [x] R2 B2: a hand poll is judged per stage even when the canonical wait follows. Commit `a506ad4`. Test:
  `test_wait_gate.StagesTest` (poll then `heavy-job wait`). Failed before the fix.
- [x] R3 B3: the proposal is the same command with its limit in the offending stage and must pass `gate_decide` and
  `bash -n`, or the text says «No hay una orden lista». Commit `33afb0c`. Tests: `test_wait_gate.ProposalTest` and the
  invariant over every denial of `FORMS`. Failed before the fix (`heavy-job wait X; echo fin` proposed
  `…; echo fin --timeout 3600`).
- [x] R4 Point 4: canonical waits have `wait_max_canonical_bound_min` (480) while 120 min stays for loops and hand-made
  waits; the proposal of a `too-long` denial uses the cap that applies. Commit `cddfaa8`. Tests:
  `test_task_watchdog_config` (defaults, wrong value, unapproved and approved override), `test_wait_gate.CanonicalBoundTest`.
- [x] R5 C4: options per subcommand are read as their CLI reads them (units, argparse prefixes, `--opt=value`, last use,
  `build-wait` default 90 min). Commit `33afb0c`. Tests: `test_supervisor_waits.BoundTest` (one per subcommand).
- [x] R6 C1: `classify` looks at the age first, the run state is read from the ledger file without a process or a lock,
  the end-of-turn path has a 2 s budget and the watcher 20 s per round; design H3 corrected. Commit `48e341d`. Tests:
  `test_supervisor_waits.ClassTest` (state read without starting `cloud-tests`, no query for a young wait, unreadable
  ledgers, a spent budget lets the turn through). Failed before the fix (4 of 5; the spent-budget test on `classify`
  alone passes by luck with the old fake, the end-of-turn one fails).
- [x] R7 C2: the supervisor's stop block looks the process up again (pid and start) and drops the record when it is gone.
  Commit `3197554`. Tests: `test_supervisor_waits_gates.OwnerGateTest` (ended wait, reused pid, wait still there). The
  first two failed before the fix.
- [x] R8 C3: each stop block of the chain stands alone (`hook.first_block`); a corrupt `sent.json` entry or count reads as
  empty. Commit `5b5074c`. Tests: `OwnerGateTest` (corrupt deliveries in four shapes, corrupt count, a raising block does
  not silence the next). Failed before the fix.
- [x] R9 Minors: the proof of a loop without a bound no longer says «acotada» (`a506ad4`; tests assert it); `pkill -f` is
  detected as the spec says and the denial names it (`f34d97e`, `test_wait_gate.RefusedAtLaunchTest`);
  `test_heavy_job_yield.test_yield_and_requeue_at_the_tail` failed 2 of 3 runs because two waiters started together queued
  in either order; they now queue one after the other (`9717c58`), the same test then passes.
- [x] R10 Point 10: the gate contract (`global/contracts/wait-gate.yaml`) has the real forms (path in front, `| tail`,
  `; tail file`, loop plus tail, `tail -f | grep`, poll plus canonical, `heavy-job run --detach` then a bounded wait,
  `cloud-tests wait … | tail`, a development server, `supervisor-lock wait` and `wait-closer` exempt), and
  `test_wait_gate.FORMS` checks the decision and that every proposal passes. Commit `33afb0c`.

## Second review fixes (independent review, fit to integrate with six changes first)

Each point has a test that fails without its fix (checked once by undoing the fix) and its own commit.

- [x] S1 C-a: a wait with no limit whose target is alive (a queued or running detached job, a cloud run in progress) is
  classified by its target (`QUEUED_TARGET` / `LIVE`), never `UNBOUNDED`, so it gives no `DEADWAIT`, no turn-end block
  and no text saying it cannot end well; the launch gate still denies new ones. Tests: `test_supervisor_waits.BoundTest`
  (running job, job queued two hours, job gone, report after the wait, another unbounded stage, a follow of a job's log,
  hand polls, turn-end check). Five failed before the fix.
- [x] S2 C-b: the advice to stop a dead wait leaves no orphans (the app's task tool first; else `kill -- -<pgid>` when the
  shell leads its group, read from `/proc`; else the pids of every member). Tests: `test_supervisor_waits.StopAdviceTest`
  (leader, not a leader, a stray, no pattern kill, the turn-end reason, a real pipeline under a real `/proc` killed by
  its group); `test_supervisor_waits_signal.CommandTest.test_text_for_a_child`. Failed before the fix.
- [x] S3 C-c: one turn-end block for all the dead waits of a session, with the same limits as before. Tests:
  `test_supervisor_waits_gates.OwnGateTest.test_several_dead_waits_give_one_block`, `OwnerGateTest.test_every_dead_wait_is_in_one_block_and_the_limits_do_not_grow`.
  Both failed before the fix.
- [x] S4 C-d: `cmd & cmd & wait` and `cmd & PID=$!; wait $PID` are not denied; each child is judged by what it is; no
  proposal wraps a build in `timeout`. Tests: `test_wait_gate.ShellWaitTest`, `ProposalTest.test_a_command_that_builds_is_never_wrapped_in_timeout`,
  the three new `FORMS`, two probes of `global/contracts/wait-gate.yaml`. Failed before the fix.
- [x] S5 C-e: a heredoc body is data: never judged, never edited by a proposal; the command that runs it is judged.
  Tests: `test_wait_gate.HeredocTest` (`<<'EOS'`, `<<EOS`, `<<-EOS`, `<<"EOS"`, two heredocs, two on one line, a command after
  it, a here-string, one inside a loop), `test_supervisor_waits.DiscoveryTest.test_the_body_of_a_heredoc_is_not_a_wait`.
  Failed before the fix.
- [x] S6 C-f: a job that holds a slot and is stalled by its vitals is signalled to its project's supervisor without
  anyone waiting in the queue (`SLOTHELD ... waiting=0`; no decision owed, nothing stopped or reordered). Tests:
  `test_supervisor_queue.VitalsInLinesTest` (`test_a_stalled_holder_is_signalled_with_nobody_in_the_queue`,
  `test_a_progressing_holder_with_nobody_queued_stays_quiet`, `test_an_unqueued_stalled_holder_owes_no_decision`). The first failed before the fix.
- [x] S7 m1: `heavy-job run --detach` output and `global/rules/trabajos-pesados.md` stop suggesting an unbounded wait.
  Test: `test_wait_gate.AdviceTextTest` (failed before the fix).
- [x] S8 m4: `until pgrep -f X` (waiting for X to appear) is not denied as «it would never end»: it is still denied (it
  waits for nothing) but the reason says it ends at once. Test: `test_wait_gate.RefusedAtLaunchTest.test_waiting_for_a_process_to_appear_is_not_called_endless` (failed before the fix).
- [x] S9 m6: a corrupt `blocks.json` cannot make a block repeat without a limit: an unreadable counter file is reset and the
  turn goes through (it applies to the three counter files, they share `waits.bump`). Test:
  `test_supervisor_waits_gates.OwnerGateTest.test_a_corrupt_counter_file_cannot_make_the_block_repeat` (failed before the fix).
- [x] S10 m7: `queue-exit --run` (and `slot-decision --run`) rejects a cloud run of another project: only the project's own
  ledger is read. Test: `test_supervisor_fairness.QueueExitCommandTest.test_a_cloud_run_of_another_project_is_rejected` (failed before the fix).
- [x] S11 m5: `closable_report` classifies with a budget (`END_OF_TURN_BUDGET_S`) inside the closing session's turn end; past it a
  session with commands running counts as working, never stuck. Test:
  `test_supervisor_waits_signal.ClosableTest.test_the_closing_report_classifies_inside_a_budget` (failed before the fix).
  Not run: the turn-end hook of the closing session itself (it only passes the budget).
- [x] S12 m2: the denial for waiting on a download says the wait fits only in the foreground. Test:
  `test_wait_gate.RefusedAtLaunchTest.test_waiting_for_a_download` (extended; failed before the fix).
- [x] S13 second retouch, point 1: a here-document body that a shell reads as its program is judged as code (the wait
  detector too) and never gets a proposal; a body that goes to a file or another program stays data. Tests:
  `test_wait_gate.ShellHeredocTest` (14 forms that feed a shell, 12 that do not, canonical waits, the bound of the shell
  reaching its body, no proposal even for a wait after it, a heredoc inside the body),
  `test_supervisor_waits.DiscoveryTest.test_the_body_of_a_heredoc_that_feeds_a_shell_is_a_wait`. Failed before the fix.
- [x] S14 second retouch, point 2: a block counter that is not a whole, finite number of zero or more (`NaN`, `Infinity`,
  a negative, a text, a float; or an `at` that is not finite) is a damaged file: it is reset and the turn goes through
  (`waits.sane_counter`). Tests: `test_supervisor_waits_gates.OwnerGateTest.test_a_counter_that_is_not_a_whole_finite_number_resets_the_file`
  and `test_a_corrupt_count_of_blocks_does_not_stop_the_blocks` (changed: a text count now passes one turn and resets).
  Both failed before the fix.
- [x] S15 second retouch, point 3: the advice to stop a wait does not name the `sleep` of a loop as «left the group», and
  claims that the other members are in the group only when none is outside it; the spec scenario says what `group_of`
  does (strays are listed for a shell that leads its group). Tests: `test_supervisor_waits.StopAdviceTest`
  (`test_a_passing_sleep_outside_the_group_is_not_called_a_stray`, `test_the_group_claim_is_made_only_when_no_member_left_it`).
  Both failed before the fix.
- [x] S16 second retouch, point 4: `SLOTHELD waiting=0` has its own announcement key, so the line that owes a decision
  is not held back up to 120 min when somebody queues; its text and the `vigilancia.md` row say it is informational and
  owes no decision; the false alarm of a long quiet job is a known limit in `design.md`. Test:
  `test_supervisor_queue.VitalsInLinesTest.test_the_idle_line_does_not_hold_back_the_line_that_owes_a_decision` (failed
  with the shared key); `test_supervisor_coverage_lint` (the repository's skill passes `skill-lint`) passes.
- [x] S17 second retouch, point 5: `heavy-job wait "$ID"` / `cloud-tests wait "$RUN"` already running: the id is read from
  the arguments of the processes under the shell (`waits.resolve_variable_targets`) and the wait is judged by that job or
  run; unreadable, it is `UNKNOWN_TARGET` (never `UNBOUNDED`, no `DEADWAIT`); another open wait in the same command is
  still judged; the launch gate still denies a new one. Tests: `test_supervisor_waits.VariableTargetTest` (the first
  three failed before the fix), `test_wait_gate.CanonicalBoundTest.test_a_wait_on_an_id_in_a_variable_is_still_denied_at_launch`.
- Known limits (m3, m8): waits inside `$(…)`, inside shell functions and the follow commands of other tools (`docker
  compose logs -f`, `journalctl -f`, `kubectl logs -f`) are not seen; the hook starts Python on every Bash call (about
  70 ms, 210 ms when it judges). Noted in `design.md`.

## 10. Checks before integration

- [x] 10.1 `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py` and
  `python3 scripts/privacy-check.py --range origin/develop..HEAD`. Check: all exit 0.
  Evidence: the validators and the privacy check exited 0 on `f97e171`.
- [x] 10.2 The `full` cloud suite on the pushed branch (`cloud-tests request --suite full --ref <branch>`, then
  `cloud-tests wait <run> --timeout 7200`). Check: a green `cloud-tests result <run>` for the branch head.
  Evidence: the `full` cloud suite, run `20261206-110436-7317`, 4026 tests, 0 failures, for the same commit `f97e171`.
- [x] 10.3 **[prod-verify]** After installation on a machine with supervised projects: `supervisor-lock waits` in each
  live supervision and `heavy-job status`. Check: every wait alive for more than 20 min appears with a class; no
  `LIVE` wait is reported dead; the holder line shows vitals; any `DEADWAIT`, `QUEUESTALL` or `SLOTHELD` decision is
  attended within one tick. Record the counts in the supervisor's registry.
  Evidence (checked 2026-12-10 around 10:50 with `supervisor-lock waits` in the 5 live supervisions): this repository
  `waits: 1 … 0 dead`; a second project `waits: 6 … 0 dead` (one `LIVE … cloud-tests wait bound=55 min`); a third
  `waits: 5 … 0 dead` (one `QUEUED_TARGET … heavy-job wait`); the other two `waits: 0`. Every wait over 20 min carries a class and no `LIVE` wait is marked dead. Re-run here later
  the same day:
  `WAIT … LIVE pid=… 6 min cloud-tests wait bound=55 min … waits: 1 in openspec-skills-toolkit-b26f25f0, 0 dead`.
  Limit: no real `DEADWAIT`, `QUEUESTALL` or `SLOTHELD` has happened on this machine (the
  `heavy-job-interventions.log` count is 0), so «attended within one tick» is not yet exercised; the live waits were
  classified correctly and none was reported dead.
