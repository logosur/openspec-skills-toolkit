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

- [ ] 2.1 Watcher poll every `waits_poll_s`, cache `<home>/waits/<key>.json`, `DEADWAIT` via `announce_once` with
  steps, quiet when paused or in fallback; add `DEADWAIT` to `GUARD_EVENTS`. Check: tests «first announcement»,
  «escalation», «not repeated inside the interval», «paused project».
- [ ] 2.2 `supervisor-lock waits` (`--json`, `--session`, `--text`, `--sent … --pid … --delivery`), `driven` from
  `presence_min`. Check: tests «text for a child», «recording the delivery», «a session the developer drives».
- [ ] 2.3 `wait-closer` and `closable`: dead waits are not work, `STUCK` category, `CLOSABLE <id> deadwait` (D10). Check:
  tests «stuck child», «finished child with a leftover loop», «a live wait is still work», and the existing closable
  tests still pass.

## 3. Turn-end gates (WW: supervisor gate; supervised session gate)

- [ ] 3.1 `waits.stop_block(owner, local)` after `cut_block` in the owner's chain, bounded per `(pid, step)`. Check:
  tests «unattended dead wait», «attended», «bounded», «the supervisor's own dead wait».
- [ ] 3.2 `waits.own_stop_block(payload)` in the supervised, questions and closer Stop paths, own subtree only, once per
  `(pid, class)`. Check: tests «a child ends its turn with a dead loop», «once per wait and class», «a legitimate wait
  does not block»; the hook still answers within its 4 s budget in a test with 2 000 synthetic processes.

## 4. Launch gate (WW: born bounded; never-ending and hand-made polls; developer waits; fail open)

- [ ] 4.1 `global/hooks/wait-gate` (PreToolUse on `Bash|mcp__.*__run_in_terminal`, background and terminal only),
  shared parsing with `waits.py`, deny log. Check: tests «the harness's usual until loop», «same loop with a bound»,
  «foreground», «canonical wait without a timeout», «eight-hour bound», «watcher is exempt».
- [ ] 4.2 Self-matching `pgrep -f`/`pkill -f`, hand-made polls of detached ids and cloud runs, developer paths. Check:
  tests «self-matching pgrep», «hand-made poll of a detached job», «waiting for a download».
- [ ] 4.3 Fail open, `wait_gate_enabled`. Check: tests «unparseable input», «turned off».
- [ ] 4.4 Wiring: line in `global/settings/hooks.supervision.json`, file in `global/modules/supervision.yaml`, contract
  `global/contracts/wait-gate.yaml` with probes (bounded passes, unbounded background denied, foreground passes,
  corrupt config still works, bad stdin passes). Check: `python3 scripts/validate-toolkit.py` exits 0.

## 5. Vitals (QF: vitals from the tree; liveness checks read them)

- [ ] 5.1 `heavy-job status` vitals with the stored sample in the state dir, 1 s fallback, text line. Check: tests
  «idle parent, busy child», «nothing moves», «unreadable tree».
- [ ] 5.2 `machine_queue` copies the vitals into holder descriptions; the «(SU PROCESO NO EXISTE)» check stays as a
  separate fact. Check: test «SLOTHELD carries the tree figures».

## 6. Stalled queue and slot holder (QF: streaks; way out; holder answers; WE: ALLIDLE)

- [ ] 6.1 Repository streaks from the git common dir of each job's `cwd`, gaps of `streak_gap_s`, state per pool in the
  supervisor home. Check: tests «two worktrees, one repository», «a gap breaks it».
- [ ] 6.2 `QUEUESTALL` and `supervisor-lock queue-exit` with its checks and renewal; `holder paused|unsupervised`.
  Check: tests «one hour in the queue», «cloud way out without a run», «a reason too short», «park, then expiry», «holder without a
  supervisor».
- [ ] 6.3 `queue_block` in the owner's Stop chain. Check: tests «missing record», «recorded».
- [ ] 6.4 `SLOTHELD` fields, `supervisor-lock slot-decision`, `slot_block`. Check: tests «twelve hours holding both
  slots», «holding one slot of two», «stalled holder», «yield refused for a non-resumable job», «decision forms
  are checked».
- [ ] 6.5 `ALLIDLE` masking bounded by `queued_exit_after_min` and the exit record. Check: the five scenarios of WE, and
  the existing wake-economy tests still pass.

## 7. Checkpoint yield (QF: arrival order kept; resumable jobs yield)

- [ ] 7.1 `run --detach --resumable`, `HEAVY_JOB_YIELD_FILE`, usage error without `--detach`. Check: test «attached
  resumable».
- [ ] 7.2 Yield request at the streak cap with waiters, exit 78 handling in the runner, new ticket at the tail with the
  same id, `yield-late` after the grace. Check: tests «off by default», «yield and re-queue», «late yield is not
  forced», «the yielded job goes to the tail», «admission still applies to the head».

## 8. Configuration (WW and QF: settings with stated defaults)

- [ ] 8.1 Keys of D17 in `global/config/supervision.json` and `global/config/heavy-job.json`, read through `settings.py`
  and heavy-job's loader with fallback and one stderr line; `wait_max_bound_min` as a *concede* key of the project
  override. Check: tests «defaults», «wrong value», «unapproved project bound», «wrong yield value»; `project-override keys` lists
  the new key with its class.

## 9. Skill, rule and coverage lint (WC; D16, D18)

- [ ] 9.1 `watch.SIGNALS` and the two lint checks in `lint.py`. Check: tests «a documented signal nobody emits», «an
  emitted signal nobody documents», «empty detector cell», «text-only rows are counted».
- [ ] 9.2 `reference/vigilancia.md`: rows `DEADWAIT` and `QUEUESTALL`, new `SLOTHELD` fields and remedies (`waits --text`,
  `--sent`, `queue-exit`, `slot-decision`), the status-report example with vitals, the `Detector` column of «Plazos»
  (text-only rows of `evidence/diagnosis.md` marked `ninguno (solo texto)`). `reference/cambios.md`: one entry (run
  `waits` once, send its texts, record pending queue exits and slot decisions). `global/rules/trabajos-pesados.md`: one
  line. `SKILL.md` untouched. Check: tests «the shipped skill», «background commands are covered», «the skill example»;
  a piece test runs `skill-lint` on the repository's skill and passes; `wc -c` of `SKILL.md` unchanged.

## 10. Checks before integration

- [ ] 10.1 `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py` and
  `python3 scripts/privacy-check.py --range origin/develop..HEAD`. Check: all exit 0.
- [ ] 10.2 The `full` cloud suite on the pushed branch (`cloud-tests request --suite full --ref <branch>`, then
  `cloud-tests wait <run> --timeout 7200`). Check: a green `cloud-tests result <run>` for the branch head.
- [ ] 10.3 **[prod-verify]** After installation on a machine with supervised projects: `supervisor-lock waits` in each
  live supervision and `heavy-job status`. Check: every wait alive for more than 20 min appears with a class; no
  `LIVE` wait is reported dead; the holder line shows vitals; any `DEADWAIT`, `QUEUESTALL` or `SLOTHELD` decision is
  attended within one tick. Record the counts in the supervisor's registry.
