# Tasks — resume-cost-approval

References: **R** = requirements of `specs/resume-cost-approval/spec.md`; **D1**–**D13** and facts **F1**–**F8** of
`design.md`. Depends on `fix/cold-wake-budget` (change `app-survives-memory-pressure`): branch from it, or rebase on it
once merged.

Rules: one task, one goal, its check before the next. Tests are synthetic (fake registry, transcripts, usage-watch
records, readings, ledger, throwaway `HOME`); no real session is woken. Locally one test file per check with
`~/.claude/scripts/heavy-job run --short --kind tests --label '<file>' -- python3 -m unittest <file>`; the affected tests
and the full suite in the cloud (`cloud-tests request --affected`). During a fallback episode the code goes to reserve
runs (`fallback-mode run add`), one task group per run, reviewed by the supervisor before it moves the branch.

## 0. Feasibility, before any code

- [ ] 0.1 From a questions session, `set_session_model claude-sonnet-5-5` on a session of its project that it did not
  start, in a turn he drives; read the target's model with `get_session`; set it back. Write what happened in
  `evidence/feasibility.md`. Settles: «Pasarlas a Sonnet» is done by the questions session, or by the supervisor.
- [x] 0.2 How reserve-provider runs and models not billed to the plan appear in usage-watch `calls/` (if at all), and
  whether the account transition timeline attributes calls without gaps. Settles D3's filter before task 2.2.

## 1. Stopped and estimate

- [x] 1.1 `lib/supervisor/stopped.py` with the five reasons of D1 and the busy test; tests for each scenario of R «One
  definition of a stopped session».
- [x] 1.2 `lib/resume_cost.py`: context of the last main call (dedup by id), cold/warm, first call at a given model,
  typical turn (session median, role median fallback), `unknown`; tests for R «The cost of a wake…».
- [x] 1.3 `resume-approval estimate --session ID... [--model M] [--json]`; contract probe.

## 2. Calibration

- [x] 2.1 Readings at every watchdog tick into `readings.jsonl` with the account id (D3); nothing on `org-mismatch`.
- [x] 2.2 Units per percent per account and window (pairs, rise ≥ 2, median of the last N); `calibrate --show`.
- [x] 2.3 Extra-usage line of D3 (dollars of the wake, spent and monthly limit) at or above `extra_usage_from_pct`.
- [x] 2.4 Test seeded with F7 (one account's five windows of 2026-12-20/21) and the three scenarios of R «Percent of each
  limit…».

## 3. Ledger and verdict

- [x] 3.1 Store under `flock` (D4): pending, batches, approvals, decision log; `admit` with GRANT / WAIT approval /
  DENIED, exit codes, `--text-file`; off answers GRANT and writes nothing.
- [x] 3.2 Single use, expiry, re-estimate factor, denial until a newer stopped event; tests for R «An approval is
  exact…».
- [x] 3.3 Thresholds of D4b (`ask_from_tokens`, `ask_from_pct`, `burst_tokens`, `burst_window_min`): `GRANT below
  threshold` logged with its figure, the 15-minute sum per account, unknown asks; `resume-approval log`. Tests for every
  scenario of R «Only an expensive wake waits for his approval».

## 4. Batch and dialog

- [x] 4.1 `ask-queue add --resume` (presentable at once, outside the partial-batch window; `ask-queue-prompt` and the
  ask gate allow it in the questions session).
- [x] 4.2 `resume-approval batch`: one open item per project (`--key resume-approval:<project>`), updated text;
  questions-session wake text; desktop notification; `fallback_questions_project`; `list`.
- [x] 4.3 `resume-approval show <batch> --dialog` (D5 text and choices, groups of 4 for «Elegir cuáles») and
  `answer <batch> --approve/--deny/--sonnet`.

## 5. Callers (D7)

- [x] 5.1 `session-nudge`: `admit` before `deliver()` for every due kind; WAIT keeps the event; DENIED records it.
- [x] 5.2 `revive`: `admit` before the memory gate; DEFER `approval`; DENIED settled; kind `approved` (D6).
- [x] 5.3 `account-switch mine` and `remote-next`: deferred «aprobación», claim renewal while waiting, `audit` does not
  count it as a difference.
- [x] 5.4 `rc.py`, the watcher's `FALLBACK_END` and `wake-next`.
- [x] 5.5 Skill reload: revive kind `skill` and the config session's `[recarga de skill]` go through `admit`; probe.
- [x] 5.6 `project-pause resume`: prints the batch estimate; texts carry the approval written after his yes in that
  session.

## 6. Sender gate (D8)

- [x] 6.1 Approval step before the memory-budget step; deny text with the figure and the batch; allow for his turn and
  for the questions-session `[reanudación]` wake; fail-safe deny with hourly notification.
- [x] 6.2 Contract probes for every scenario of R «The sender gate…».

## 7. Rules, skill, config

- [x] 7.1 Piece `resume-approval` (D10), default off, with its contract and its row in the optional-pieces reference; the machine override (on) is private config, not the toolkit.
- [x] 7.2 Rule texts of D11 in neutral words (no quote of his order or answers); supervision skill §8 and the
  questions-session duties in its reference files, a one-time reload step in `cambios.md`.

## 8. Verification and install

- [ ] 8.1 Replay of F1 (D13): first-call total within ±15 % of the recorded cache writes, 5-hour percent in 55–95 %.
  - Status 2026-12-21: the first replay gave about +23 % over the recorded cache writes. Cause not established, so no
    code was changed. Reading `Estimator.estimate` (`resume_cost.py`), D2, F2 and `evidence/` shows no defect and no data:
    `evidence/` holds only feasibility notes, and no per-session pairs of the replay are committed.
  - What the code does: a cold session is priced as if its whole last context (`ctx` of its last main call) were rewritten
    as a one-hour cache write. The figure can only be above the recorded writes when part of that context was still
    cached or read at the first call. It cannot be below them for a cold wake, so the error is in the safe direction
    (an over-estimate asks more often, never less). That is why no constant was fitted: lowering it from one case could
    send an expensive resume out without asking.
  - Candidate causes, none checked (each makes real writes smaller than the context):
    1. a prefix common to every session of the account (tool definitions, the start of the system prompt, the
       global instructions) still cached from another session woken seconds earlier in the same burst, so the first
       call reads it (`cr`) instead of writing it;
    2. a session classed cold by `idle`, `no-process` or `account-changed` whose last call was less than an hour before
       the wake, so its cache was still warm;
    3. the replay compares the estimate (`first_call + typical turn`, field `sum`) or the context including `cr`
       against `cw5 + cw1h` of the first call only, mixing two definitions.
  - Data missing to settle it: for each of the 15 targets of F1, the usage-watch rows of its first call after the wake
    (`in`, `cw5`, `cw1h`, `cr`, `ts`), the `ts` and `ctx` of its last call before it, and the `cache` and `context` that
    `resume-approval estimate --json --now <wake time>` gives. With those, compare `cw5 + cw1h` with `context` per session:
    a ratio near 1 for sessions idle more than an hour and well below 1 for the rest points to cause 2; a constant gap of
    about the shared prefix on every session points to cause 1. Then decide whether the estimator needs a rule for
    a shared warm prefix, or the replay only needs one definition on both sides.
- [x] 8.2 Affected tests and full suite in the cloud; catalog validation.
- [x] 8.3 Integrate after `fix/cold-wake-budget`. Install in the order of D12: first the piece enabled in the private
  override and `admit` wired into revive and the gate, then the rule and skill texts. Remove the interim drop-in and
  reload; check the environment and a dry run of `session-nudge` (R «…interim hold…»). Keep `revive_max_per_pass` and
  `low_cap_plans` unless he says otherwise.
- [ ] 8.4 One real batch on the machine, answered by him in a questions session; decision log shows WAIT, dialog,
  answer, GRANT, spent.
