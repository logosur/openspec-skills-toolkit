# Design — resume-cost-approval

References: facts **F1**–**F8** below; D-numbers are this change's decisions. «Budget change» means
`app-survives-memory-pressure` on `fix/cold-wake-budget`, and its D6–D8.

## Facts

- **F1 — The burst (2026-12-21).** 03:57:59–03:58:24 `session-nudge` LIMIT to six sessions (two SENT, four HELD by a
  bypass recipient); 03:59:21 `reanimar-supervisoras` ran `revive`, which planned 13 targets (4 stalled supervisors,
  9 report sessions of the 02:00 slot) and sent them by 04:00:18; 04:00:32 «You've hit your 5-hour limit». Sources:
  `~/.claude/state/session-nudge/nudges.log`, `~/.claude/supervisor/revive.log`, `~/.config/Claude/logs/main*.log`.
- **F2 — Why a wake is expensive.** The prompt cache of a main session lives one hour (`cw1h` in usage-watch records)
  and is per account. A wake after that, or after an account switch, writes the whole context again: the first call's
  `cache_creation` equals its context. Measured in the burst: 3.8 M tokens of cache writes for 15 sessions.
- **F3 — The wakers.** Through a tool call (so through `cross-project-message-gate`): the app task
  `account-switch-resume` (texts from `account-switch mine`), `reanimar-supervisoras` (texts from `revive --json`),
  supervisors resuming their CUT sessions (skill §8), `project-pause resume` texts, `wake-next`. Not through any hook:
  `session-nudge` (socket delivery; kinds LIMIT, APIERR, QUESTION, HANDOFF), the Remote Control pings of
  `account-switch remote-next`, `rc.py` admission, and the `FALLBACK_END` signal of the watcher (it starts a turn in the
  supervisor's live process).
- **F4 — All fifteen sessions of F1 had a live process.** The budget change gates only «cold = no live process»
  (`cold_wake.is_cold`), so it would not have stopped F1.
- **F5 — Per-call records.** `~/.claude/state/usage-watch/calls/YYYY-MM-DD.jsonl`: `id`, `ts`, `model`, `in`, `cw5`,
  `cw1h`, `cr`, `out`, `ctx`, `session` (CLI id), `kind`, `agent`. Duplicates by `id` exist and must be dropped.
  Prices per MTok `[in, cw5m, cw1h, cr, out]` in the `usage-watch` piece.
- **F6 — Plan readings.** `account-switch`'s `usage()` (with its shared cache, the reader `fallback-mode` uses) returns
  `five_hour` and `seven_day` `{utilization, resets_at}` for the CLI's organisation; it says `org-mismatch` when the CLI
  and the app are in different organisations. The app's `get_usage` also lists per-model weekly windows (e.g. «Weekly ·
  Fable»). No component turns tokens into percent today.
- **F7 — Calibration data that exists.** On 2026-12-20/21 each 5-hour window of one account ended at about
  $33–50 list price (five windows). The current account's plan has no 5-hour window (only weekly ones).
- **F8 — The questions session.** the questions session (title in the supervision skill) is a small session (Sonnet low; two of
  them were on Opus low on 2026-12-21) that presents `ask-queue` items in dialogs; `questions_wake.py` tells the
  supervisor when it was answered. Several projects have none (unsupervised projects, the vault, `~/.claude`).

## D1 — «Stopped» (`lib/supervisor/stopped.py`)

- `stopped(session) -> (bool, reasons)`, reasons a subset of `no-process`, `idle`, `limit-cut`, `account-changed`,
  `paused`. A session in a turn now (busy in the CLI status, or `isRunning`) is never stopped: a message to it is read at
  its next tool round and starts nothing.
  - `no-process`: `cold_wake.alive()` is false (the budget change's definition, reused).
  - `idle`: last activity (newest of: last call in usage-watch, transcript mtime) older than `stale_after_min` (60).
  - `limit-cut`: its last turn ended on a usage-limit error (the same detection `session-nudge` uses for LIMIT).
  - `account-changed`: an account transition (`Login-state transition` in the app log, or `account-switch` event) is
    newer than its last call.
  - `paused`: `project-pause` lists its project.
- One definition for every caller (D7) and the gate (D8), as `cold_wake.py` is for the memory budget.

## D2 — The estimate (`lib/resume_cost.py`)

For one session, from its own records (F5), deduplicated by message id:

- **Context** = `in + cw5 + cw1h + cr` of its last main call (`ctx` when present). No call recorded: the transcript's
  last assistant `usage`; neither: `unknown` (shown as such, the batch still asks).
- **Cache state**: cold when `stopped` has `idle`, `no-process` or `account-changed`; warm otherwise.
- **First call** = context priced as a cache write (`cw1h`) when cold, as a cache read (`cr`) when warm, at the model it
  will run on (its current model, or Sonnet for the «Pasarlas a Sonnet» variant; a model change always writes cold).
- **Typical turn** = median tokens and list price of that session's last `turn_sample` (10) turns, excluding the
  first call of each; no history: the median of its role (supervisor, report, questions, worker) on the machine.
- Shown as «al menos <first call>», «turno típico ≈ <typical turn>» and the sum. Tokens and USD list price; the
  per-window percent comes from D3.
- Batches sum their sessions; sessions that share nothing do not share cache, so the sum is exact for the first calls.

## D3 — Percent of each limit (`resume-approval calibrate`)

- **Readings.** Every watchdog tick stores the plan reading (F6) with the account id, `{at, window, utilization,
  resets_at}`, in `~/.claude/state/resume-approval/readings.jsonl`. The account id is the app's current account (the
  same source `account-switch status` uses). An `org-mismatch` or missing reading stores nothing.
- **Units per percent.** For two readings of the same account and window with the same `resets_at`, the list price of
  every call recorded on this machine between them (F5) divided by the rise in `utilization`. The calibration is the
  median of the last `calibration_samples` (20) pairs whose rise is at least 2 points; fewer pairs: uncalibrated.
- **Percent of a wake** = its price / units per percent, per window the account has, next to the window's current
  utilization and reset time («5 h: ≈ 18 % (ahora 41 %, se renueva 08:50)»).
- An uncalibrated window says «sin calibrar» and shows the current utilization only. Nothing is guessed.
- **Paid extra usage.** When the reading says extra usage is enabled and a window the wake falls in is at or above
  `extra_usage_from_pct` (95), the dialog also shows the dollars that wake would bill (its list price) next to the
  month's spent and limit («≈ 6,20 $ de uso extra; gastado 0,00 $ de 40,00 $ este mes»). At 98 % weekly that is the
  figure that matters.
- **Which calls count (feasibility 0.2).** usage-watch records carry no account: a call belongs to the account that was
  current at its `ts` by the transition timeline of D1. Calls of reserve-provider runs (`fallback-mode`) and of models
  not billed to the plan are left out; task 0.2 checks how they appear in the records before 2.2 relies on it.
- **Seed.** F7 is entered as the first samples of webmaster's 5-hour window by the calibration's test, never by hand in
  the state.
- `resume-approval calibrate --show`: units per percent per account and window, with the sample count.

## D4 — The approval ledger and the verdict (`resume-approval`)

- Store: `~/.claude/state/resume-approval/` under `flock`: `pending.json` (one entry per target waiting:
  `{target ids, project, source, reasons, text, first_asked, last_asked, estimate}`), `batches.json`, `approvals.json`
  (`{target, batch, decision: approve|deny|sonnet, at, expires, spent_at}`), `decisions.log`.
- `resume-approval admit --source S --target ID... [--text-file F] [--json]` (what every waker calls): per target
  `GRANT` (not stopped; or an unspent approval younger than `approval_valid_min`, 60), `DENIED` (he said no to this
  target in a batch newer than its last `stopped` event), or `WAIT approval` (recorded or refreshed in `pending.json`
  with the waker's text) when the wake is expensive by D4b; a stopped target whose wake is cheap by D4b gets
  `GRANT below threshold`, logged in `decisions.log` with its figure. Exit 0 when all granted, 75 otherwise. The memory budget (`wake-admit`) is asked after a
  GRANT, as today.
- **Re-estimate at send.** An approval carries the estimate he saw; if the estimate at send is above
  `reestimate_factor` (1.5) times it, the verdict is `WAIT approval` again with the new figure (the context grew, the
  account changed).
- **Spent once.** The sender gate (D8) or the in-code waker marks `spent_at` when it lets the wake out; a second wake
  of the same target needs a new approval.
- **Denied** is settled for that event: the waker drops the target (revive: settled, no attempt spent; account-switch:
  `resume_deferred` with `resume_why: "denegada"`, not a difference in `audit`; session-nudge: the event key recorded as
  done). A new stopped event (a new limit cut, another switch) asks again.
- **Off** (`enabled: false`, the toolkit default): every target `GRANT`, nothing written: today's behaviour.

## D4b — Which wakes are expensive

The developer asked that the approval apply only to projects or sessions that would spend many tokens, leaving the
figure to the supervisor. The supervisor set the figures from the machine's own records (usage-watch `calls/`, 19–21 Dec):

- **What a wake costs.** The last context of 125 main sessions: 10th percentile 127k tokens, median 131k, 75th 184k,
  90th 261k, none above 300k (compaction at 320k). About 126k of it is the instructions every session loads, so a
  cold wake of any session writes at least that. At the `usage-watch` list prices a cold write of 130k is about 1.0 $
  on Opus and 0.5 $ on Sonnet; a 5-hour window ended at 33–50 $ (F7), so a cold wake of a fresh Opus session is about
  2–3 % of a window, and one of a large session (250k+) about 5–6 %. The burst of F1 was fifteen of them at once.
- **So a single fresh session is not «muchos tokens»; a large one is, and so is a burst of small ones.** A wake is
  expensive, and waits for his yes, when **any** of these holds:
  1. its cold first call (D2) writes `ask_from_tokens` (200 000) tokens or more: about a fifth of the sessions, the
     ones well past the instructions' floor;
  2. its percent of any calibrated window (D3) is `ask_from_pct` (5) or more: this catches an expensive model even
     below the token figure;
  3. the cold first-call tokens of the wakes let out below the threshold in the last `burst_window_min` (15) minutes on
     this account, plus this one, reach `burst_tokens` (500 000): the fourth cheap cold wake in a quarter of an hour
     asks, so F1 can not happen through many small wakes. Only wakes really let out count: a look (`--peek`) adds
     nothing, a target counts once however often it was asked, and the targets granted inside one question count
     against each other;
  4. its estimate is `unknown` (fail safe).
- A warm wake (D2: cache read) costs a tenth of an input token per token of context: it never reaches 1, and adds 0 to
  the sum of 3.
- A cheap wake is `GRANT below threshold`: nothing is asked, nothing is pending, `decisions.log` keeps its tokens,
  percent and source, and `resume-approval log` lists them, so he can see what went out without him.
- A wake asked by rule 3 says so in the batch («varias reanudaciones seguidas: <n> en 15 min, <tokens> en total»).
- The figures are configuration (D10); the toolkit default is the same as this machine's.

## D5 — The batch in the project's Preguntas session

- **Batching.** `resume-approval batch` (run by the watchdog timer and by `admit` itself) groups `pending.json` by project
  and keeps one open batch per project, `ask-queue` item with `--key resume-approval:<project>` and the new flag
  `--resume`. A new pending target updates the open item's text; an answered batch closes it and the next targets
  open a new one.
- **Not a final-batch item.** `--resume` items are presented at once, like `--radical`, and are outside
  `ask_partial_batch_window_h`; `ask-queue-prompt` and the ask gate treat them as presentable in the questions session
  at any time.
- **Getting it in front of him.**
  1. The questions session of the project (title from `questions_session_title(s)`) is woken with a fixed short text
     («[reanudación] hay una tanda de reanudaciones que decidir: `resume-approval show <batch>`»). This wake is the one
     exempt wake (D9); its own estimate is printed at the top of the dialog.
  2. A desktop notification at the same time (`routines notify`, or `notify-send` when absent) with the project, the
     number of sessions, the total tokens and the percent of the tightest window.
  3. **No Preguntas session:** the batch goes to the questions session named by `fallback_questions_project` (machine
     override; the toolkit default is `null`) and, with none, waits with the notification only;
     `resume-approval list` shows it from any session. Nothing resumes meanwhile (his answer 3).
- **The dialog** (written by `resume-approval show <batch> --dialog` so every questions session shows the same text):
  - context: what woke them (sources), when, what they were doing (title), and that nothing resumes without his answer;
  - a table: session, model, cold/warm, tokens of the first call, typical turn, USD list, percent per window;
  - the total, and each window's current use and reset;
  - choices: «Reanudar todas», «Elegir cuáles» (then multi-select questions of at most 4 sessions each, most expensive
    first), «No reanudar ninguna», «Pasarlas a Sonnet y reanudar» (with its own total).
  - after the answer: `resume-approval answer <batch> --approve ID... --deny ID... [--sonnet ID...]`; for `--sonnet`
    the questions session changes those sessions' model (`set_session_model claude-sonnet-5-5`) before writing the
    approvals. Chosen in that session by him: it is his order, not an agent's model choice.

## D6 — Delivery after the yes

- The waker that asked sends on its next pass (it gets `GRANT`).
- Wakers whose own window may have closed by then (an account-switch claim of 30 min, a nudge run) leave the target in
  `pending.json` with its text; `revive --json` lists every approved, unspent target with a new kind `approved` and that
  text, so `reanimar-supervisoras` delivers it (it already sends what `revive --json` names). Whichever goes first marks
  it spent; the other gets `GRANT` no more.
- A session that no longer exists, or that he woke himself meanwhile (activity after the approval): the approval is
  closed as `settled`.

## D7 — The callers

| Waker | Today | With this change |
|---|---|---|
| `session-nudge stuck --send` | socket delivery, no hook, cap 6 per run | `admit --source nudge-<kind>` per due target before `deliver()`; WAIT keeps the event pending; DENIED records it done |
| `revive` (`reanimar-supervisoras`) | memory gate + cap + (budget change) cold targets to `wake-admit` | every planned target to `admit --source revive` first; WAIT is a `DEFER` line (no attempt spent); new kind `approved` |
| `account-switch mine` / `remote-next` | plan admission + (budget change) memory budget | rows and Remote Control pings to `admit --source account-switch|rc-ping`; WAIT is `resume_deferred` «aprobación»; the claim is renewed while rows wait, within `account_switch_ttl_s` |
| `rc.py` | memory admission | `admit --source rc` |
| watcher `FALLBACK_END` / `wake-next` | (budget change) `wake-admit` | `admit --source fallback-end|wake-next` before emitting |
| `project-pause resume` | prints texts to send | prints the batch estimate; with his order in that session, the session shows it and asks him (he is present) before sending; the texts carry the approval |
| supervisor resuming CUT sessions (skill §8) | sends at once | the gate (D8) answers; the skill says to call `admit` and leave WAIT targets to the batch |
| skill reload (`revive` kind `skill`; the config session's `[recarga de skill]` notice) | every supervisor that has not reloaded, paused projects included, once per version | `admit --source skill-reload`; a stopped supervisor waits for the batch like any other (a rule change must never wake them all) |

## D8 — The sender gate

- The budget change's rule (after `_decide()`, captured output, fails open) gains a first step: with approval on, a
  recipient that `stopped()` calls stopped needs `admit` to answer `GRANT` for it (which spends the approval). WAIT or
  DENIED denies the send with the figure and the batch («esperando su decisión en Preguntas de <proyecto>»), and says
  not to ask the developer from this session.
- The memory-budget step stays after it, unchanged.
- **Fail-safe direction.** The budget rule fails open (a broken heavy-job must not stop wakes). This rule does not:
  his answer 3 is «wait». An error in `stopped()` or `admit` denies with `resume-approval-error` in the decision log and
  a desktop notification, once per hour. The only open path is a turn he drives (D9).

## D9 — What is never gated

- A turn he drives (the ask gate's presence rule; writing in a session is deciding).
- The wake of a questions session for a `--resume` batch (otherwise nothing could ever ask), with its estimate shown in
  the dialog it opens.
- A session in a turn; a session active within `stale_after_min`, not cut, same account, project not paused.
- Subagents and teammates (`resolve()` «not a local peer»); remote and cloud sessions.
- New sessions (`start_session`).

## D10 — Configuration

Piece `resume-approval` (new): `enabled` (false in the toolkit; true in this machine's override), `stale_after_min` 60,
`approval_valid_min` 60, `reestimate_factor` 1.5, `turn_sample` 10, `calibration_samples` 20,
`fallback_questions_project` null, `extra_usage_from_pct` 95, `notify` true, and the thresholds of D4b:
`ask_from_tokens` 200000, `ask_from_pct` 5, `burst_tokens` 500000, `burst_window_min` 15 (`ask_from_tokens` 0 asks for
every stopped target, as his first answer). The prices come from the `usage-watch` piece; nothing is copied.

## D11 — Rules and skill text

- `produccion-es-preproduccion.md` and `desatencion-sin-preguntas.md`: a third interruption before the final batch:
  an expensive resume of a stopped session waits for his approval, with its cost, presented by the questions
  session at once.
- `cambio-de-cuenta.md`: the resume after a switch is no longer «sin preguntar»: rows wait for his approval; the
  claimant runs `mine` until no row is pending or deferred by memory, and leaves rows deferred by approval to the batch.
- `proyectos-en-pausa.md`: `project-pause resume` shows the estimate and his yes in that session is the approval.
- `supervisor-decide-lo-documentado.md`, supervision skill §8 (CUT) and the questions-session duties (`--resume`
  items first, the dialog of D5, `resume-approval answer`).
- `cierre-con-todo-publicado.md` and the final batch: an unanswered resume batch is not «waiting for him» unless it was
  presented (as today for any question).

## D12 — The interim hold

`~/.config/systemd/user/supervisor-watchdog.service.d/hold-nudges.conf` (`Environment=SUPERVISOR_NUDGE=`) has turned off
`session-nudge` since 2026-12-21 04:37, so the one waker with no cap does not wake anything until this change is
installed. It also stops what `session-nudge` does besides resuming: copying open dialogs to `ask-queue` (OPEN_DIALOG)
and the HANDOFF and QUESTION notices. The install task removes it (and runs `systemctl --user daemon-reload`) only
after `session-nudge` asks `admit`.

- **Other interim brakes of the same night**, in the machine's private config (they are caps, not his approval):
  `revive_max_per_pass: 2` (supervision piece) and `resume_admission.low_cap_plans: ["pro", "max"]` (account-switch
  piece: Max plans resume after a switch in waves of 2 every 10 min, stopping at 60 % of the 5-hour window, instead of
  all rows at once). They stay after the install unless he says otherwise: the approval comes first and they still pace
  what he approved.
- **Install order.** This change edits five global rules and the supervision skill; a change of either makes `revive`
  (kind `skill`) and the config session's `[recarga de skill]` notice wake every supervisor once per version. So the
  piece is switched on (`resume-approval.enabled: true` and `admit` wired into revive and the gate) **before** the new
  rule and skill texts are installed; installing them first would repeat the burst of F1.

## D13 — Verification

- Feasibility first (tasks 0.x): `set_session_model` from a questions session on a session it did not start (else «Pasarlas
  a Sonnet» goes through the project's supervisor), and how reserve runs and non-plan models appear in usage-watch
  records (for D3's filter).
- Probe: a skill-reload target of a stopped supervisor gets `WAIT approval` from revive and from the gate.
- Unit tests with synthetic records, registry, transcripts and readings (no real session is woken).
- **Replay of F1.** With the records of 2026-12-21 03:50–04:01 and webmaster's calibration from its 12-20 windows,
  `resume-approval estimate` over the 15 targets of F1 must give a first-call total within ±15 % of the cache writes
  actually recorded for them (≈ 3.8 M), and a 5-hour percent between 55 % and 95 %. If it does not, the estimate or the
  calibration is wrong.
- Gate probes in its contract: stopped without approval → deny with the figure; approved → allow and spent; second
  send → deny; he drives → allow; questions-session `--resume` wake → allow; error → deny (fail-safe).
- On the machine after install: one real batch in one project's questions session, answered by him; the decision log
  shows `WAIT`, the dialog, `answer`, `GRANT`, `spent`.

## D14 — Findings after the install (2026-12-21)

- **Speed.** One `admit` took 9 s for one target and about 11 s more for each further one, while its client waits 30 s:
  with four stopped supervisors after a reboot every question timed out and the four waited for ever. The cause was
  that the call records (about 240 000 lines) were parsed again for the estimator, for each calibration pair of each
  window and for the last call of each target. Now a run reads each day file once (`resume_cost.records_scope`, keyed
  by the file's size and modification time, held only while the run lasts), prices an interval from an index of the
  records instead of a new reading, and computes each calibration once. No cache on disk: one target went from 8.3 s to
  4.3 s and four from 46 s to 5.6 s on the real records, with the same answers.
- **Timeout.** The client asks again target by target, within one further timeout, after a timeout on several, and
  remembers for 120 s that a target timed out (only against callers with the same or a shorter timeout). The end-of-turn
  hook asks with 1.5 s, cannot retry, and used to repeat the failed question at every turn; now it does not.
- **Burst.** Rule 3 counted every row of every look, so one session looked at eight times made «8 wakes in 15 min».
  A look adds nothing; a wake is the ask that is not a look (the sender gate's), counted once per target. Targets
  granted inside one question still count against each other.
- **A session without a process.** After a reboot the CLI registry is empty, so a stopped session had no folder, no
  CLI id and no project: its pending entry was filed under no project, no question reached the developer and its
  usage was not found by its CLI id (the estimate said `unknown`). `stopped.identity` now takes the CLI id, folder and
  title from the app's record of the session (the newest copy across the account folders, read through usage-watch's
  cached reader) whenever the registry has no row or no folder; the project is the supervision's name for that folder
  (a worktree belongs to its repository, a folder that was removed is read from the worktree conventions), and a pending
  entry written without them is completed on the next pass. A session that still cannot be placed is named in the
  supervision's log and in one desktop notice, once.
- **What changes when the CLI id is resolved.** The context, the typical turn, the role and the last activity are read by
  CLI id, so a session that used to be `unknown` (and so always asked about) now has a real figure and may be below the
  threshold, and `event` is dated (a denial holds only for the current stop). The batch of an entry sits in the project's
  checkout, not in one of its worktrees.
