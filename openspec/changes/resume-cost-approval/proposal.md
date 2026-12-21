# Proposal — resume-cost-approval

> **Created:** 2026-12-21, from a request of the developer right after the audit of a burst of automatic wakes that
> emptied a 5-hour window in about a minute.
> **Status:** PROPOSED. Documentation only; nothing is implemented. Built on `fix/cold-wake-budget` (change
> `app-survives-memory-pressure`, D6–D8), which is not merged yet: this change reuses its sender gate, its ledger and the
> list of callers it wires, and must be integrated after it or together with it.
> **Supersedes:** the brief of the queued reserve run «cold-wake part 3: cold cache + LIMIT nudges» (branch
> `fix/cold-wake-tokens`). Everything that run was meant to cover (a live session with a cold cache, the LIMIT nudges)
> is covered here, with his approval instead of a memory budget as the verdict.
> **Related, not edited:** `app-survives-memory-pressure` (memory budget, still applied after an approval),
> `account-switch-plan-admission`, `fallback-switch-resume`, `usage-watch`.

## The order

The developer asked that every resume of a session or project first report how many tokens and what percent of the
limit it will spend, in every project, and that he decide whether it goes ahead or something else is done. (His exact
words are kept in the private override, not in this public repository.)

His four answers in the dialog that followed:

1. **What is gated:** every stopped session: any wake of a stopped session (cut by a limit, account switch, pause, dead
   process, or more than 1 h without activity), whether a script, a scheduled task or a supervisor launches it. His own
   messages are never gated: writing in a session is already deciding.
2. **Where he decides:** in each project's questions session: the dialog opens in the session the questions session (title in the supervision skill) of each project (not in one machine-wide session).
3. **Without an answer:** wait until he answers: nothing resumes without his yes; pending wakes pile into one
   batch per project that is updated, never into dozens of questions.
4. **Threshold:** first «always». **Replaced the same night:** the approval applies only to projects or sessions that
   would spend many tokens, and the supervisor decides how many tokens are «many». Only
   expensive wakes wait for him; the supervisor set the figures from the machine's data (D4b): a wake asks when its
   cold first call writes 200 000 tokens or more, when it costs 5 % or more of a calibrated window, when the cheap wakes
   let out in the last 15 minutes already add up to 500 000 tokens, or when its cost is unknown. Cheaper wakes go out
   without asking and are logged with their figure.

## Why

On 2026-12-21 between 03:58 and 04:00, when the 5-hour window of one account reopened, two automatic wakers
resumed about fifteen sessions at once: `session-nudge` sent its LIMIT notice to six sessions and the app task
`reanimar-supervisoras` (`supervisor-lock revive`) sent thirteen wakes in 64 s. Each woken session rewrote its whole
context as a cache write (200k–750k tokens; the cache lasts one hour and does not cross accounts), most of them on
Opus, 3.8 M tokens of cache writes in two minutes, about $28 at list price of a window that held about $37. The same
pattern emptied that account at 08:07, 00:45 and (later) 13:47 of the previous day.

Nothing told him before it happened, and nothing let him choose. The existing brakes do not answer his order:

- `revive_max_per_pass` (set to 2 the same night) spreads the cost over passes but spends it all the same;
- the memory budget of `app-survives-memory-pressure` paces cold starts for the machine's memory, not for the plan's
  tokens, and only counts sessions whose process died: all fifteen sessions of 03:58 had a live process;
- `session-nudge` delivers through the session socket, so no hook sees it, and it has no cap of its own.

## What changes

1. **One definition of «stopped»** (`lib/supervisor/stopped.py`), shared by every waker and by the sender gate: not in a
   turn, and any of no live process, more than `stale_after_min` (60) since its last activity, its last turn cut by a
   usage limit, the account changed since its last call, or its project paused.
2. **A cost estimate per session** (`lib/resume_cost.py`, CLI `resume-approval estimate`): tokens of the first call of
   the wake (its context, written cold or read warm, by model) plus a typical turn of that session; list price with the
   `usage-watch` prices; percent of every limit window the account has (5-hour, weekly, per-model weekly), from a
   calibration of units per percent per account and window. An uncalibrated window says «sin calibrar», never a guess.
3. **An approval ledger and a verdict** (`resume-approval`, its state under `~/.claude/state/resume-approval/`): a stopped
   target whose wake is expensive (D4b) is `WAIT approval` until he approves it; a cheap one is `GRANT` with its figure
   logged; an approval is one-shot, names exact session ids and expires. The
   memory budget of `wake-admit` still applies after it.
4. **One batch per project, shown in that project's Preguntas session**, with every session, its tokens, the total and
   the percent of each window, and the choices «Reanudar todas», «Elegir cuáles», «No reanudar ninguna» and «Pasarlas a
   Sonnet y reanudar». A desktop notification goes out with the totals at the same time. Pending wakes of the same
   project update the open batch.
5. **Every waker asks before it sends:** the sender gate (`cross-project-message-gate`, for every `SendMessage` /
   `send_message`: the account-switch task, supervisors resuming CUT sessions, project-pause resume texts, `wake-next`,
   revive), and, in code, the wakers that bypass the hook: `session-nudge` (LIMIT, APIERR, QUESTION, HANDOFF over the
   session socket), the Remote Control pings of `account-switch remote-next`, `rc.py`, and the fallback-end watcher.
6. **Delivery after the yes** is done once, by the waker on its next pass or, when its window has passed, by revive's
   new `approved` target kind; the ledger marks each approval spent.
7. **Rules and skill text** say it: a new interruption before the final batch («una reanudación espera su sí»), in
   `produccion-es-preproduccion.md`, `desatencion-sin-preguntas.md`, `cambio-de-cuenta.md`, `proyectos-en-pausa.md`,
   `supervisor-decide-lo-documentado.md` and the supervision skill (§8, CUT; the questions session's duties).
8. **The interim hold is removed at install:** until this change is installed, a systemd drop-in turns off
   `session-nudge` on this machine (`supervisor-watchdog.service.d/hold-nudges.conf`, written 2026-12-21 04:37).

## Out of scope

- Deliveries the app makes by itself (its own task notifications, scheduled task runs): no hook sees them (F9 of
  `app-survives-memory-pressure`). A scheduled task run is a new small session, not a resume.
- Starting a new session (`start_session`): not a resume.
- Changing any session's model by itself: only his choice «Pasarlas a Sonnet» does it, for the sessions he picked.
- Limits of other products (claude.ai chat, the phone app) consumed outside this machine: they move the percentages
  and only show up as calibration noise.
