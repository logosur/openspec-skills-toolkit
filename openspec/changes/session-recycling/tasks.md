# Tasks — session-recycling

Requirement references: **SR** = `specs/session-recycling/spec.md`. Design decisions: **D1**–**D13** and facts **F**/**H**
in `design.md`.

## 0. Feasibility, before any code (real app, throwaway sessions only)

Every test runs on throwaway sessions:
- the parent opens them in a turn the developer began;
- they are titled `recycle-probe-<n>` and sit in a scratch folder outside any project, so no lock or supervision sees them;
- they are archived at the end.

Each test writes its observation to `evidence/feasibility.md`: what was done, what the app answered, and the transcript
and CLI ids before and after. Each ends with the branch it selects. No test touches a real supervisor.

- [x] 0.1 **Remote Control without a client (H4, B13).** *Observed (`evidence/feasibility.md`): a clear with Remote
  Control on is accepted (the probe with no client; production self-clears, whose client state the logs do not keep).
  Remote Control is off while the cleared session has no process and the app switches it on again when the next one
  starts. With a client connected: not observed. Settles: B13 is «client connected» only. The record field B13 reads
  does not mean that (same file, «The flag behind B13»).*
  - Steps: probe P1 (idle) gets Remote Control on, with no client connected. The parent calls clear on P1. Then the
    same with a client connected (the developer's phone or a browser).
  - Then, if the first clear is refused: Remote Control off on P1, clear, Remote Control on. Note the bridge copy's
    title before and after.
  - Settles: B13 is «client connected» only (first clear accepted), or «Remote Control on» (refused). In the second
    case, add to task 4.4 the off/clear/on sequence through the scheduled task, and to 5.2 a titles sync check for the new
    bridge copy.
- [x] 0.2 **What wakes a cleared session; does its watcher survive (H3).** *Observed: the background job dies with the
  clear and nothing wakes the session. Settles: branch B.*
  - Steps: probe P2 starts `bash -c 'sleep 90; echo DONE'` with `run_in_background`, then clears itself (`"self"`) and
    ends its turn.
  - Observe:
    - whether the process is still alive after the clear (`ps`);
    - whether its exit starts a turn in the fresh context, and what that turn receives;
    - whether anything else starts a turn.
  - Settles: branch A of D9 (survives and wakes) or branch B (killed, or survives without waking). Record which.
- [x] 0.3 **SessionStart on a clear; owner mapping (H1, H2).** *Observed (`evidence/feasibility.md`): the hook does not run
  at the clear but when the next message starts a process, with `source: "startup"`, never `clear`; the CLI session id
  changes and the app session id stays. Inferred from log order: the app record still held the old `cliSessionId` when
  the hook ran. Settles: H2 «another value», which the hook branches already match (D15.25, D15.27); H1 «lagging»: the
  first wake's message carries the pick-up or role text. The 2 s retry was not added: every supervisor start the hook left a
  trace for resolved its owner without it.*
  - Steps: the probe folder's `.claude/settings.local.json` (never the user-level settings) declares a SessionStart hook
    that appends its stdin payload to a scratch file. The parent clears P3.
  - Record:
    - `source`;
    - `session_id` before and after;
    - the CLI record (`sessionId`, `hostSessionId`);
    - the app record (`cliSessionId`) at the moment the hook ran, and 5 s later.
  - Settles:
    - H2 (source `clear`: the two SR «SessionStart hook gives a recycled …» requirements hold as written; another value: the hook branch matches that value);
    - H1 (records already updated: no change; lagging: the pick-up text also goes in the first wake's message, and
      `local_owner_of` retries once after 2 s for `clear`).
- [x] 0.4 **Lock, titles and the skill proof across a clear.** *Observed on production clears instead of P4
  (`evidence/feasibility.md`): the lock keeps its owner and mailbox, `status` says `MINE`, recorded titles are unchanged
  and the fresh context records the skill proof again. The Stop block for a missing proof was never triggered (every
  supervisor loaded the skill first); only the unit tests cover it. Settles: D1 holds as written.*
  - Steps: in a scratch `SUPERVISOR_HOME`, P4 acquires a test lock (`supervisor-lock acquire`), sets `--skill-seen`, has
    a title. The parent clears P4.
  - Check:
    - `status --session <P4>` still says `MINE`;
    - `titles --json` proposes no rename;
    - `get_session` shows the same title;
    - the Stop gate, with `skill_seen` set before the clear and the clear recorded as `cleared_at`, blocks P4's next
      turn end until it invokes the skill (D7, «The skill proof»).
  - Settles: D1 holds as written, or the lookups that break are added to task 3.
- [x] 0.5 **What a fresh context carries (H5).** *Observed on production clears instead of P5 (`evidence/diagnosis.md`,
  M3): median first call 133 968 tokens over 64 recycles, no skill re-attached, and loading the supervision skill adds a
  median 7 867. The sequence «two skills, then one again» was not run as written. Settles: base only, then base plus
  what is invoked; `fresh_base_tokens` and `pickup_tokens` stay as D16 calibrated them.*
  - Steps: P5 invokes two skills, then clears itself. In the fresh context it invokes one of them again. Record the
    context breakdown (the app's context view, or the first assistant record's `usage`) right after the clear and after
    the second invocation.
  - Settles: `fresh_base_tokens` and `pickup_tokens` (D4) for this machine. Expected: base only, then base + one skill.
    Record the measured numbers in `evidence/diagnosis.md`.
- [x] 0.6 **Starter rights after DETACH (H6).** *Observed: the app refuses a parent that clears a detached helper.
  Settles: branch «message».*
  - Steps: the parent starts P6 as its child, then detaches it to the top level as `titles` asks for a questions session,
    then calls clear on it. Also try clear on a session the parent did not start.
  - Settles: «clear» (accepted: D6 as written) or «message» (refused: helpers clear themselves on the supervisor's
    message; SR «Helpers» branch).
- [x] 0.7 **Cache lifetime and usage reading (H7, T2).** *Observed: the 1-hour lifetime on the probe's first response (the
  7-day share and the 6, 30, 90 minute gaps were not measured); the usage cache holds only a boolean, so `--usage-pct`
  stays required.*
  - Steps:
    - over the last 7 days of usage-watch records, measure the share of `cw1h` against `cw5` in supervision sessions,
      and, for wakes after idle gaps of 6, 30 and 90 minutes, whether the first call was a cache write or a read;
    - check whether anything under `global/scripts/lib/supervisor/` already reads the account's usage percentage.
  - Settles:
    - `cache_ttl_min` (5 or 60);
    - whether `--usage-pct` stays required (D13).

## 1. Configuration and reading

- [x] 1.1 Add the `recycle` object to `global/config/supervision.json` and `settings.DEFAULTS`, with per-key validation
  (SR «Off restores today's behaviour»; D12), including `max_context_tokens` (default 200 000, 0 = off, other invalid
  values keep 200 000).
  Check: unit tests for each wrong type (string, negative, `null`, list, map) keeping the default; `enabled` wrong is off;
  `max_context_tokens` 0 stays 0.
- [x] 1.2 Transcript reader for context now, compactions and post-compaction context (SR «Context size and compactions»).
  Check: fixtures with 0, 1 and 3 compactions, a sidechain call that must be ignored, an unreadable file, and a scan over
  budget.

## 2. Detector

- [x] 2.1 Triggers T1–T6 with their episodes, and the saving formula (SR «due only when…»; D3, D4). T2 only through
  `--usage-pct` (0.7: no usage reading exists).
  Check: one test per scenario of that requirement; mutating each threshold comparison makes a test fail.
- [x] 2.1b Trigger T7, the context ceiling `max_context_tokens` (SR «The context ceiling makes a recycle due…»; D3):
  once per crossing from below, bound by the blockers and the minimum saving, evaluated by `recycle`, `beat`, `wait` and
  the Stop gate, off with 0.
  Check: one test per scenario of that requirement (below, exactly at, above with a blocker, 0, invalid, one episode per
  crossing); mutating `>=` to `>` makes the «exactly at» test fail.
- [x] 2.2 Blockers B1–B13 (SR «runs only when no blocker holds»; D5). Reuse `providers.pause_of`,
  `ask_gate.developer_present`, `developer.developer_messages`, census and the ask queue; never re-implement presence.
  Check: one test per blocker scenario; each blocker alone holds a due recycle.
- [x] 2.3 `supervisor-lock recycle [--session] [--json] [--usage-pct] [--wait-timeout]` with exit codes 0, 1 and 10 (5 is
  already `NOT OWNER`), `RECYCLE-OFF`, and the per-session report of D13b (context now, ceiling in force, tokens to the
  ceiling, trigger, first blocker).
  Check: self-test checks for each exit code, with output tokens; a test that the JSON answers the ceiling question.

- [x] 2.4 `recycle --report [--days N] [--json]` (SR «Recycles are measured»; no earlier task covered it): each recycle of
  the last days with role, trigger, `ctx_before`, first context after, mean of the next 20 main-chain calls and the
  pick-up delay; reads markers, logs and transcripts only and works with the option off.
  Check: the scenario of that requirement, the 20-call cap, the day window, the history-log fall-back, no write.

## 3. Baton

- [x] 3.1 `recycle --baton-path` with the template and its fall-back (SR «written to the configured path»).
  Check: default, template, relative template, unknown placeholder.
- [x] 3.2 `baton --lint` with every finding of SR «The baton lint finds structural problems» and «… stale or missing hand-over content».
  Check: one fixture per finding plus a clean baton; mutation of the size and age checks fails a test.

## 4. Apply, clear and pick-up

- [x] 4.1 `recycle --apply`, `--done` (`queued|cleared|declined|error`), `--picked-up` with the marker and logs; `cleared_at`
  set only on an observed clear (SR «Applying a recycle leaves a marker and logs», «A clear counts only when observed…», «pick-up is confirmed»; D7).
  Check: refusal writes nothing (lock file and marker directory unchanged); success writes the marker and both log lines
  and leaves `skill_seen` unchanged; `--done self --result cleared` exits 7; `--picked-up` without a marker exits 7.
- [x] 4.1b Stop exemption of the applying turn, and the skill check that treats `skill_seen < cleared_at` as missing
  (SR «The applying turn ends without being reopened», «A clear counts only when observed…»).
  Check: the scenarios of those two requirements (guard entry exempt once, only one Stop exempt, the developer writing
  during the recycle gets the developer block and `not-cleared`, the skill proof after the clear); with the exemption code
  removed, the guard-entry scenario fails; with the user-record check removed, the developer scenario fails.
- [x] 4.2 SessionStart branch for `clear` with a fresh marker, per role, after the pause/fallback branch and only with the
  option on, as an optimisation (SR «SessionStart hook gives a recycled supervisor its pick-up text» and «A recycled
  helper gets its role text»; 0.3 not observed).
  Check: scenarios of that requirement, plus `compact`/`startup`/`resume` unchanged byte for byte.
- [x] 4.3 Wake of the fresh context, **branch B** selected by 0.2: the `recycled` reason in `revive` with its text (the
  applying turn already ends under the single exempt Stop of 4.1b). No `--after-recycle` and no `PICKUP`.
  Check: the scenarios of SR «A cleared supervisor is woken by the scheduled task»; `rc.off_rows` skips a session between
  its clear and its pick-up.
- [x] 4.4 Scheduled task: deliver `recycled` targets (and, only if 0.1 required it, the Remote Control off/clear/on steps)
  in `global/scheduled-tasks/reanimar-supervisoras/SKILL.md`.
  Check: contract probe in `global/contracts/` for the new reason; the task text names no project.
- [x] 4.5 Clear dropped and pick-up failed detection (SR «pick-up is confirmed and a failed pick-up falls back»).
  Check: both scenarios.

## 5. Signals and gate

- [x] 5.1 `RECYCLE` line in `beat` (stderr) and as a `wait` exit, in a cycle and in guard, once per episode (SR «Recycles are
  signalled by beat and wait»).
  Check: a guard watcher exits once per idle stretch; a cycle watcher does not repeat.
- [x] 5.2 Stop-gate block, at most `stop_blocks_max` per session and trigger episode, placed after the developer, cut and
  titles blocks (SR «The Stop gate and the scheduled task enforce a runnable recycle»).
  Check: the gate-limit scenario; a held recycle never blocks.

## 6. Helpers and children

- [x] 6.1 Helpers (message branch from 0.6): role texts (naming the brief's file and section; `wait-closer` for the closing
  session) by `recycle --wake-text`, the recycle message printed by `--apply --target <helper>`, and the exempt first
  Stop of the helper (SR «Helpers clear themselves when the supervisor asks», «A recycled helper gets its role text»; D6).
  Check: scenario «Idle closing session cleared» and «Closing session after a recycle»; a questions session with an asked
  item is never cleared; `wait-closer` alone does not hold the closing session (B6).
- [x] 6.2 Children, behind `roles` containing `child` (SR «Children»).
  Check: dirty worktree, unpushed commit, check not recorded, developer-started child: each refuses.

## 7. Skill and rule texts

- [x] 7.1 Supervision skill references, in Spanish like the rest of the skill, with code and commands in English:
  - `vigilancia.md`: the `RECYCLE` and `PICKUP` rows of the signal table, and the self-recycle order;
  - `arranque.md`: the pick-up after a recycle;
  - `registro-y-cierre.md`: the baton next to the registry, and what goes where;
  - `anti-patrones.md`: never clear with work in flight, never clear a session the developer drives, never copy the
    registry into the baton;
  - `cambios.md`: a dated entry with the one-time steps.

  Check: `supervisor-lock skill-lint` passes; the core stays under its limit.
  Done: the five references changed, `SKILL.md` untouched (13 921 bytes). `skill-lint` of the installed skill with these
  reference changes patched in passes; `skill-lint` of the repository copy of `SKILL.md` already failed before this
  change (two anchors missing: that copy lags the installed one), so it cannot be the gate here.
- [x] 7.3 Add `model: sonnet` to the frontmatter of the source `global/scheduled-tasks/account-switch-resume/SKILL.md`.
  Check: the catalog validator passes.
- [x] 7.2 Default proposal texts of `large-context` and `large-context-group` in `global/scripts/lib/usage_watch/config.py`
  (SR «large-context points to recycling»).
  Check: usage-watch self-test passes; the text contains no `supervisor-lock`.

## 8. Repository checks

- [x] 8.1 Self-test checks for every exit code and signal; unit tests in `scripts/toolkit/tests/pieces/`.
  Check: `supervisor-lock self-test` passes on the repo copy.
- [x] 8.2 Validators and privacy check.
  Check: `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py` and
  `python3 scripts/privacy-check.py --staged --require-private` exit 0.
- [x] 8.3 Full suite in the cloud (`cloud-tests request --suite full --ref <branch>`); its green is cited with
  `cloud-tests result <run>`.
  Evidence: cloud run `20261210-022345-535c`, suite `full`, ref `feature/session-recycling`, sha `badaa1c`:
  `full-suite: tests=4456 failures=0 errors=0 steps_failed=0` (unittest discover 4323 OK, 13 skipped; the from-zero
  install try passed). Re-checked 2026-12-10 with `cloud-tests result 20261210-022345-535c` (state `done`, exit 0) and
  `git merge-base --is-ancestor badaa1c origin/develop` (yes: merged by PR 154).

## 9. Production verification (after install, with the option on in the private override)

- [ ] 9.1 [prod-verify] **Helpers first.** Turn on `roles: ["questions", "closer"]` only. Over 48 hours, compare with the
  48 hours before:
  - per helper, the cold-write tokens of each first response after an idle gap over the cache lifetime;
  - the number of helper wakes that rewrote more than 100 000 tokens.

  Accept when the median cold write per helper wake falls below 120 000.

  **Measured 2026-12-29 — not met.** Wake = first response of a questions or closing session after more than 60 min
  idle; cold write = its cache-write tokens (local usage records).

  | window | wakes | median cold write | over 100 000 |
  |---|---:|---:|---:|
  | 48 h before (12-20 to 12-22, recycling off) | 50 | 181 474 | 49 |
  | 48 h after (12-22 to 12-24) | 71 | 148 504 | 71 |
  | 12-22 to 12-29 | 142 | 149 809 | 140 |

  In the 48 h after, the median is 157 229 for questions sessions and 126 831 for closing ones; per helper it is below
  120 000 in 2 of 15 (1 of 16 before). The helpers-only stage lasted a few hours, not 48: `supervisor` was added the
  same evening. Missing: a median below 120 000. From 12-22 evening on, 12 of 19 helper recycles were declined (mostly:
  Remote Control on, instructions still pending for the developer, or a cold wake that cost more than it saved).
- [ ] 9.2 [prod-verify] **Supervisors.** Add `supervisor`. Over the next account rotation and 48 hours, compare against
  `evidence/diagnosis.md` M2:
  - the cold-write tokens in the 40 minutes after the rotation;
  - the mean context per supervisor call;
  - `recycle --report` (context before and after, pick-up delay);
  - every `PICKUP-FAILED`.

  Accept when no pick-up failed, and the mean supervisor context per call is at least 25 % below the 48 hours before.
- [x] 9.3 [prod-verify] **Calibration.** If 9.2 shows the fresh context after pick-up more than 20 % above
  `fresh_base_tokens + pickup_tokens`, or 0.7 found a cache lifetime other than 60 minutes, update the defaults and
  record the decision in `design.md` (new D-entry with the numbers).

  **Done on 2026-12-29.** The 15 confirmed supervisor pick-ups report a context of 167 136 to 281 942 (median 194 240),
  all more than 20 % above `fresh_base_tokens + pickup_tokens` = 117 000; the first call alone, before the pick-up, has a
  median of 134 728 (15 % above). Questions sessions once reloaded have a median of 156 364 against 100 000 (4 samples;
  their first call, 136 655). New defaults and their derivation in `design.md` D16. Task 0.7's cache lifetime (1 hour)
  asks for no change.
- [ ] 9.4 Archive the change (`/archiva-tarea session-recycling`).

## 10. Review fixes (independent review of 2026-12-05, verdict «not fit»)

Each item: first a test that reproduces the finding and fails, then the fix, then the test green. The tests live in
`scripts/toolkit/tests/pieces/test_session_recycling_review.py` unless the item says otherwise.

- [x] 10.1 **The asking command is not work in flight (defect 1).** B6 and `baton --lint` skip the chain of processes
  that runs the command itself (this process and its ancestors: the Bash tool's `bash -c`, the hook's shell); any other
  shell child of the session still holds it (D15.20).
  Check: `OwnCommandIsNotInFlightTest`: `recycle`, `--apply`, `baton --lint` and the Stop hook run through a `bash -c`
  child of the session's process; a second background command still gives `held=B6` and `in-flight-unlisted`.
- [x] 10.2 **The context is read from the end, within a byte cap (defect 2).** `ctxread` reads at most the last 4 MB of a
  transcript and keeps what it learned on disk (`ctxcache/`, checked by inode, size and the bytes before the point
  read), so the next process reads only what was appended; a scan over its budget or an unreadable file is a row with
  `no_data` (and a `NO-DATA` line), never a silent «not due». The Stop hook's recycle block evaluates only its own
  session and takes the others from the last full evaluation (D15.22). `open_subagent` and the other walks already read
  a bounded tail.
  Check: `BoundedReadTest`: a cold read of a 300 MB transcript takes under 0.5 s and reads under 8 MB, the next process
  reads under 64 KB, the budget gives `budget`, an unreadable file a `no_data` row, and the Stop block with twelve
  300 MB sessions opens only its own transcript in under 1 s.
- [x] 10.3 **A recycle that never happened fails by itself; the exemption needs the queued clear (defect 3).** The one
  exempt Stop is the first after `--done … --result queued`, inside `pickup_deadline_min` of the apply; past that
  deadline with neither a clear nor a pick-up the marker gets `expired_at`, the episodes are re-armed, B11 lifts, `wait`
  prints `RECYCLE-EXPIRED` once and `revive` names a supervisor of it with no watcher running (D15.24). The detector's
  own state lock is no longer taken twice when a marker changes inside `evaluate`.
  Check: `ExpiredRecycleTest`: no exemption without the queued clear, one with it, expiry lifts B11 and demands the
  watcher, `wait` signals once, `revive` names the supervisor until a watcher runs.
- [x] 10.5 **B2 is a fresh developer input only (defect 5).** B2 holds while the newest genuine developer input in the
  session is under `fresh_min` old; the presence window and dialog presence no longer hold it (D15.23). B3 is unchanged.
  Check: `FreshPresenceTest`: a message 2 minutes old holds B2, one 4 minutes old does not, a dialog answered an hour ago
  with `no-limit` does not, an unanswered message still gives B3.
- [x] 10.6 **Background subagents are work in flight (defect 6).** B6 and the lint count every subagent of the session's
  live CLI process whose `meta.json` has no `finished` (D15.21), besides the foreground call without its result.
  Check: `BackgroundSubagentTest`: a running one holds B6, the lint and `--apply`; a finished one, one of an older
  process and one of a session without a live process do not.
- [x] 10.4 **A cleared helper is owed its role text until it is delivered after the clear (defect 4).** Detector
  (`role_text_due`, and such a helper is not due for a new recycle), signal (`ROLE-TEXT` in `recycle`, `RECYCLE-ROLE` in
  `wait`, once per clear), gate (the owner's Stop, at most `stop_blocks_max` times per helper and clear) and the order in
  the output of `--apply --target <helper>`. The SessionStart hook answers on any source while the text is due (D15.25).
  Check: `HelperRoleTextTest`: the apply output names `--wake-text`, the detector and `wait` name a cleared helper once,
  the Stop blocks up to the limit, the text delivered after the clear ends the gate, a text printed before the clear is
  printed again after it, and a `startup` after the clear gets the text.
- [x] 10.11 **A helper's exemption waits for its queued clear (defect 11).** Same rule as 10.3: a helper Stop before
  `--done … --result queued` is not exempt.
  Check: `ExpiredRecycleTest.test_a_helper_stop_before_its_clear_is_queued_is_not_exempt`.
- [x] 10.7 **The pick-up notice is not repeated once the wake reached the supervisor (defect 7).** `revive` names a cleared
  supervisor only while its app record shows no CLI session id (the «Already woken» scenario of the spec, D15.26); a
  session woken and later left without a process is named again.
  Check: `WokenSupervisorTest`: a cleared supervisor nobody woke is named, a woken one is not, and one that lost its
  process after the wake is named again.
- [x] 10.8 **The baton is named at every re-entry of a cleared owner (defect 8).** The Stop block that asks for the skill
  ends with the baton path and the `--picked-up` command while the pick-up is pending, and the owner's SessionStart gives
  the pick-up order on `startup`, `resume` and `compact` too while the clear was observed inside the deadline (D15.27).
  Check: `BatonNotOverlookedTest`: the skill block after a clear names the baton, without a clear it names none, a
  `startup` after the clear gets the pick-up order and today's text after `--picked-up`, the hook observes the clear
  itself, and a `startup` without a clear keeps today's text.
- [x] 10.9 **`--json` off says why and names the ceiling (defect 9).** With the option off, `RECYCLE-OFF` goes to stderr
  and the document carries `off` and the `max_context_tokens` in force; with the option on the document carries
  `max_context_tokens` at its top (D13b, D15.28).
  Check: `OffOutputTest`, and the option-off test of the detector file.
- [x] 10.10 **A held crossing is not signalled (defect 10).** The «One episode per crossing» scenario contradicted D14.15
  and the code; the scenario is corrected and split (a held crossing does not exit `wait`; two runnable crossings exit
  twice), and D3 agrees (D15.29). No code changed.
  Check: `WaitTest.test_the_second_crossing_is_signalled_again` and `test_a_held_recycle_is_not_signalled_until_it_can_run`
  (both already green).
- [x] 10.12 **The block for the owner starts with the registry (defect 12).** The Stop block lists the steps of D7 in
  order: registry, baton and its lint, apply (D15.30). The skill's `RECYCLE` row says the same.
  Check: `SelfRecycleBlockTest`: the block names the registry before the baton, and the lint before the apply.

## 11. Defects found by observing real clears (D17)

- [x] 11.1 **B13 reads the app's rule.** `remoteControlSpawn` without `detachedAt`, not `steeredByRemoteClient`.
  Check: `BlockerTest.test_b13_*`.
- [x] 11.2 **The SessionStart after a clear is recognised.** The owner and the helpers are matched by the CLI session id
  the hook runs under; helpers are found through the CLI session file. Check: `AppRecordLagsTest`.
- [x] 11.3 **The order says what a decline is.** Check: `ClearOrderTest`.
- [x] 11.4 **The account-switch hook fits its 10 s.** Check: `HookCostTest` (in the account-switch test file).
