# Design — session-recycling

## Context

Labels: **FACT** read in the code or measured; **INFERENCE** follows from facts; **HYPOTHESIS** to be settled by a task 0.x;
**UNKNOWN** nobody has observed it yet.

| # | Statement | Label | Evidence |
|---|---|---|---|
| F1 | Nothing recycles a session today; a decision of 2026-11-11 rejected it with a 200 000 window | FACT | no clear/restart path in `global/scripts/lib/supervisor/`; vault decision log |
| F2 | A supervisor right after a compaction: ~165 000 tokens, ~76 000 conversation, ~90 000 fixed base | FACT | `evidence/diagnosis.md` M1 |
| F3 | A cold wake costs context × write rate; after the last rotation 5.31 M tokens, 23 % of the window; helpers spent 98 % of their cost on it | FACT | `evidence/diagnosis.md` M2 |
| F4 | The SessionStart hook is wired for `startup|resume|clear|compact` | FACT | `global/settings/hooks.supervision.json` |
| F5 | `_hook_decide` gives `compact` its own text («do not invoke the skill again») and every other source, `clear` included, the «new process» text («invoke the skill again, re-arm, tick») | FACT | `hook.py`, SessionStart branch |
| F6 | The hook finds the lock owner by mapping the CLI session id to the app's `local_…` id through the CLI records (`sessionId`/`hostSessionId`) and the app records (`cliSessionId`) | FACT | `census.local_owner_of` |
| F7 | The lock stores `skill_seen`; the Stop gate blocks while the skill file is newer than the load (`lint.skill_newer`) or `skill_seen` is missing | FACT | `hook.py`, Stop branch |
| F8 | The Stop gate refuses a turn end without a watcher process `supervisor-lock wait --owner <id>` (`wait_armed`), once; the second time it lets it pass and notifies | FACT | `hook.py` |
| F9 | Presence of the developer is decided by `ask_gate.developer_present` (newest genuine input within `presence_min`, an answered dialog with `dialog_presence_min`) and `ask_gate.present_verdict`; both read the session's transcript | FACT | `ask_gate.py`, `human_turns.py` |
| F10 | The developer's unattended messages to a supervisor are found by `developer.developer_messages` in the transcript (last 6 h) and quoted by `developer_block` / `developer_context` | FACT | `developer.py` |
| F11 | `closing.closer_attending` is true when the closing session has a live process; the questions session's state is the ask queue (`asked` items) | FACT | `closing.py`, `account-switch` 4c |
| F12 | An account switch kills the CLI processes, and with them every watcher; `account-switch` wakes supervisors, closers and questions sessions with their own texts | FACT | `account-switch` docstring 4b–4e |
| F13 | The vault path is known only to the `routines` piece (`vault_dir`); `supervision` depends only on `core`, and a piece may cite only its module or its dependencies | FACT | `global/config/routines.json`, `global/modules/*.yaml`, validator rules `global-*` |
| F14 | The registry lives in `<checkout>/.claude/context/supervisor/` (git-ignored); `REGISTRY_BIG` fires over its size limit | FACT | `projects.py`, `watch.py` |
| F15 | usage-watch computes the context of each call as `in + cw5 + cw1h + cr`; rule `large-context` fires on 20 calls in a row over 150 000 and only proposes «compact or restart» | FACT | `usage_watch/collect.py`, `rules.py`, `config.py` |
| F16 | Clear (app primitive): a fresh transcript, same folder, model, permissions, settings and session id; on the caller itself once its turn ends, or on an idle session the caller started; refused for pinned, on-screen, queued-message or live-work sessions and for a session serving a Remote Control client; a queued self-clear is dropped if a user message arrives first or the session is stopped or archived; the developer can bring the old conversation back | FACT | the app tool's own description |
| F17 | `start_session` is refused in a turn the developer did not begin | FACT | the app tool's own description; `SKILL.md` «Abrir sesiones» |
| H1 | A self-clear changes the CLI session id, and the records of F6 follow before SessionStart fires | Observed: the id changes and the app record **lags** (D17) | task 0.3 |
| H2 | SessionStart fires on an app clear with `source: "clear"` | **False**: it says `startup`, when the next message starts a process (D17) | task 0.3 |
| H3 | A background job of the session (the watcher) survives a self-clear and its exit wakes the fresh context | UNKNOWN | task 0.2 |
| H4 | A session with Remote Control on but no client connected can be cleared | Observed: it can | task 0.1 |
| H5 | After a clear, only the skills invoked again are attached; nothing of the old conversation is re-attached | HYPOTHESIS (F16 says «nothing carries over») | task 0.5 |
| H6 | The app still treats the supervisor as the starter of a questions session after `DETACH` moved it to the top level | UNKNOWN | task 0.6 |
| H7 | The app's prompt cache lifetime for these sessions is 5 min or 1 h | UNKNOWN (usage-watch records `cw5` and `cw1h` separately) | task 0.7 |

**Settled by the feasibility run (`evidence/feasibility.md`).** H3 fails (a background job dies with the clear and
nothing wakes the session): branch B of D9 is the only wake. H6 fails (a parent cannot clear a detached helper): helpers
clear themselves on the supervisor's message. H4 holds without a client; with a client it was not observed. H1 and H2 were
not observed, so nothing depends on the SessionStart hook. H7: the 1-hour lifetime was seen; the 7-day share was not
measured. The decisions that follow from these results are D14.

## Goals / Non-Goals

**Goals:**
- No supervision session keeps an old context through a foreseeable cold wake when a fresh one is cheaper.
- A recycled session continues where it stopped, from what is on disk, without asking the developer anything.
- Nothing is recycled when it could lose work in flight, a developer order or a dialog.
- With the option off, everything behaves as today.

**Non-Goals:** see `proposal.md`.

## Decisions

### D1 — Clear the same session; never replace it with a new one
The mechanism is the app's clear (F16), not a new session. A clear keeps the session id, so everything that hangs from
it stays valid with no migration: the lock owner, the `mailbox` and `closer` links, the title, the sidebar position and
Remote Control.

*Rejected: a brand-new session plus `reclaim --session NEW --from OLD`.* `start_session` is refused in an unattended turn
(F17), and recycling is unattended by nature. It would also need the lock links, titles and sidebar rewired, and the old
session archived. `reclaim` stays for its current use: a relief session in a developer turn.

### D2 — Due versus runnable
A recycle has two independent conditions:

- **due**: a trigger of D3 fired and the saving of D4 is above the minimum;
- **runnable**: no blocker of D5 holds.

The detector reports both. A due recycle that is not runnable waits and is re-evaluated at each `beat`, `wait` poll and
Stop. A recycle is never forced past a blocker.

### D3 — Triggers: before a foreseeable cold wake first, compactions only as a backstop
The saving exists only when the next wake would be cold anyway (D4). So the main triggers predict a cold wake:

| Id | Trigger | Applies to | Default |
|---|---|---|---|
| T1 | **Long idle ahead.** The session is about to wait longer than the cache lives: it arms a watcher with `--timeout` above `cache_ttl_min`, enters guard (`beat --phase guardia`, whose watcher waits 21 600 s), or, for a helper, has been idle `helper_idle_min` | all roles | `cache_ttl_min` 60, `helper_idle_min` 60 |
| T2 | **Rotation ahead.** The account's usage of the current window is at or above `rotation_usage_pct` | all roles | 90 |
| T3 | **Cycle boundary.** A cycle closes (F9 verdict written) or a new one opens (`beat --phase F1` from guard) | supervisor | on |
| T4 | **Compactions.** Compactions since the last recycle (or the session start) reach `after_compactions` | all roles | 2 |
| T5 | **Big after compaction.** The context right after the latest compaction is at least `post_compact_tokens` | all roles | 150 000 |
| T6 | **Age.** Time since the last recycle or start reaches `max_age_h` | all roles | 0 (off) |
| T7 | **Context ceiling.** The session's current context (the reading of D4) is at or above `max_context_tokens` | all roles | 200 000; 0 turns it off |

T1 and T2 are the ones the measurement points to. T4 and T5 catch a busy session that never idles. T6 is off, because age
alone predicts no cost. A trigger fires once per *episode*: T1 per idle stretch, T2 per usage window, T3 per cycle, T4 and
T5 per compaction, T6 per day, T7 per crossing of the ceiling from below. The Stop gate counts its blocks per episode.

**T7, the size ceiling.** The other triggers predict a cold wake; T7 is a pure size limit that needs no prediction, so a
session that is busy and never idles still gets a bound. Above about 200 000 tokens the cost of re-reading the context on
every call overtakes, in a few calls, the one-off cost of writing a fresh context of about 113 000 (fixed base plus the
pick-up). Rules:
- It is *due* when `ctx_now >= max_context_tokens` (the same reading as D4) **and** the saving of D4 reaches the role's
  minimum. A value of 0 turns T7 off; any other invalid value keeps 200 000 (D12).
- It is applied at the **end of the current turn**, without waiting for the session to go idle (the owner reads it in
  `beat`, in `wait` and at its Stop), under the same blockers (D5) as every other trigger. A helper is cleared only once it
  is idle, because B7 holds while it is busy.
- **One episode per crossing from below.** The detector keeps, per session, whether the last reading was above the
  ceiling. A reading below the ceiling re-arms it, which a recycle or a compaction causes. The first reading of a session
  already above the ceiling counts as a crossing, so a session that was above when the option was switched on is not
  ignored. Between two crossings a held recycle stays due but is not signalled (D14.15).

**T2 needs a usage reading.** `wait`, `beat` and the Stop hook cannot ask the app for the account's usage, so until task
0.7 finds a reading the supervision package can use, T2 fires only when the supervisor itself runs
`recycle --usage-pct N` with the number the app's usage tool gave it (the skill tells it to, in each tick where it
already reads that tool). The signals and the gate carry T1 and T3–T6 only. This is stated so T2 is not taken for
automatic.

**A process restart is not a trigger.** A restart (app restart, crash, account switch) cannot be predicted from inside the
session. T1 already recycles the idle sessions that such a restart would wake cold, and T2 covers the rotation that is
foreseeable.

*Rejected: N compactions as the main trigger.* A session that compacts often is busy, so its cache is warm and the
recycle saves less there. The session that costs the most is the idle one whose next wake is cold (M2: 22 of 36 had been
idle 7 h).

*Rejected: lowering the compaction window instead.* The developer ruled it out (D11).

### D4 — The saving formula and the per-role minimum (calibration: `evidence/diagnosis.md`)
- `fresh` = what the session held once reloaded after its last recycle (marker `ctx_after`; `ctx_floor` keeps it while the
  next recycle is not measured), else the estimate `fresh_base_tokens + pickup_tokens[role]`. The estimate alone missed
  the floor a session cannot go below: one measured at 155k after reloading was due again for a supposed 55k. A
  `declined` or `error` written later on the marker of a recycle whose clear is on record (the next signal turned down
  with `--done`) does not discard its measurement.
- `saving = ctx_now − fresh`, where `ctx_now` is the context of the session's newest main-chain assistant call
  (`input + cache_creation + cache_read` of its `usage`), read from its transcript tail. Supervision does not import
  usage-watch (F13), so it does this small read itself.
- The recycle is due only if `saving ≥ min_saving_tokens[role]`.

| Key | Default | Source of the default |
|---|---|---|
| `fresh_base_tokens` | 135 000 | D16: median first call after a clear (was 97 000, from M1 and task 0.5) |
| `pickup_tokens` | supervisor 60 000, questions 20 000, closer 3 000, child 10 000 | D16: supervisor and questions measured; closer and child still INFERENCE (one role text) |
| `min_saving_tokens` | supervisor 40 000, questions 30 000, closer 30 000, child 40 000 | M2: helpers woke at 135 000–293 000, supervisors at 150 000–290 000; for a session without a reload measurement these are due from 235 000 (supervisor), 185 000 (questions, child) and 168 000 (closer), see D16 |

Why the saving pays (INFERENCE from M2): a cold wake of an old context costs `ctx × w`; the fresh one costs `fresh × w`,
and every later call reads `fresh` instead of `ctx` at the read rate `r`. At 165 000 the first wake alone saves about
`55 000 × w`; at 288 000, about `178 000 × w`. With a warm cache (a wake inside the TTL) the old context costs `ctx × r`,
which is less than `fresh × w`. So T1 waits until the cache would be cold, and a recycle never runs just before a wake
that is already scheduled inside the TTL (a watcher with `--timeout ≤ cache_ttl_min` is not T1).

**Recalibrate when** task 9.2 shows the fresh context after the pick-up above `fresh` by more than 20 %, or when the
cache TTL found in task 0.7 is not 60 minutes.

### D5 — Blockers: when a due recycle must not run
Evaluated for the target session right before `--apply` and again in the hook. Any one blocks:

| Id | Blocker | How it is read |
|---|---|---|
| B1 | Project paused, or machine-wide fallback episode | `providers.pause_of`, `providers.fallback_of` |
| B2 | The developer drives the session | a genuine developer input here (a message, an answered dialog) less than `fresh_min` old, the threshold of «he is driving it»; neither `presence_min` nor dialog presence (D15.23) |
| B3 | An unanswered developer message | `developer.developer_messages` newer than the session's last assistant turn end |
| B4 | A merge, rebase, cherry-pick or revert in progress in any checkout of the project | git state files (`MERGE_HEAD`, `rebase-merge/`, `rebase-apply/`, `CHERRY_PICK_HEAD`, `REVERT_HEAD`) |
| B5 | A deploy or install under way | a «Trabajo en vuelo» row of the registry of type deploy, install, merge or integration not in a final state; the project's deploy lock held (`flock` file named in the project's runbook, when the registry names it) |
| B6 | Work in flight that reports back to the session | live child processes of the session's CLI process other than its own watcher (`supervisor-lock wait --owner <id>` for the owner, `supervisor-lock wait-closer` for the closing session); a subagent `tool_use` without its `tool_result` in the transcript tail; a heavy job or cloud run of the project waited by this session (a «Trabajo en vuelo» row whose owner is the session and whose state is not final) |
| B7 | The session is busy. The session that runs the command itself (`--session` equals the target) is exempt: it is busy by definition | census `status == busy` |
| B8 | Questions session: an open dialog, or queue items `asked` to it | an `AskUserQuestion` without result in its tail; `ask-queue` items in state `asked` with `to == session` |
| B9 | Closing session: busy, or a candidate it took and has not finished | census status; the closer's assigned CLOSABLE rows not in a final state |
| B10 | The app refused a clear of this session less than `declined_wait_min` ago | the marker's `declined_at` |
| B11 | A previous recycle not picked up yet | a marker with `applied_at` and no `picked_up_at` |
| B12 | The target is not a session of this lock (the owner itself, its questions session, its closing session, or a child it opened), or it is a child the developer started. Nothing here lets the owner *clear* another session: a helper or child is asked by message to clear itself (D6, D14) | the lock's records and the app record of the target (`spawnedFrom`) |
| B13 | The session was started from Remote Control and not detached from it: the app refuses to clear it (D17) | the app record's `remoteControlSpawn` present without `detachedAt` |

A blocker found at Stop never blocks the turn: it only means «not now». The detector names the first blocker it found.

### D6 — Helpers first: they clear themselves when the supervisor asks
They are the purest case (M2: 98 % of their cost at a wake was old conversation), and their state is on disk: the ask
queue for the questions session, `closable` and the registry's «Cierres» for the closing session.

- **Who clears: the helper itself** (task 0.6: the app refuses a parent that clears a detached helper). The supervisor runs
  `recycle --apply --session <owner> --target <helper>`, which writes the marker and prints the **recycle message** to
  send. The message starts with the automatic marker `[reciclar sesión]`, so no reader takes it for the developer's input
  or an answer. The helper runs `recycle --done <its id> --result queued`, queues a clear of itself and ends its turn.
  No code path has the supervisor call the app's clear on a helper.
- **The helper's applying turn ends without being reopened**: its first Stop after it queued its clear is exempt under
  the same rules as the owner's (D7, D15.24), so the closing session's own Stop check and the supervised gates cannot
  reopen it.
- **No baton, no wake.** The next notice the helper gets lands in a small context. The hook cannot be relied on (H2 not
  observed), so the role text travels **at the start of the supervisor's next message** to that helper:
  `recycle --wake-text <helper>` prints it (and the hook returns the same text when it does fire). It says:
  - who it is, and for which lock;
  - where its state lives;
  - **where its brief is.** Today a helper knows its job from the supervisor's first message, and the clear drops it. The
    role text names the file and section of the supervision skill that hold the brief the supervisor uses to open it
    (`reference/f5-decisiones.md`, «La sesión de preguntas»; `reference/f4b-cierre-de-sesiones.md`, the closing
    session's brief), and tells the helper to read it first;
  - **for the closing session, re-arm `wait-closer`**, because the clear killed its watcher (H3 fails), and, when
    `remote_control_always` is on, to switch Remote Control on again (the clear leaves it off).
- **A helper needs no pick-up deadline.** It may sleep for hours after its clear, and that is correct. For a helper the
  recycle is complete once the clear is observed; `PICKUP-FAILED` is a supervisor-only finding.
- **Never** with B8 or B9. A cleared questions session would lose the open dialog (the same loss `account-switch` 4c works
  around after a switch).

*Rejected: helpers recycle themselves on a timer.* They have no watcher of their own for that, and the rule would live in
two places. *Rejected: the revive reason `recycled` also wakes helpers.* It would cost an extra fresh wake that the next
real notice makes unnecessary.

### D7 — The supervisor recycles itself, with a baton, at a safe point
Order of one recycle (runs at a turn end; the clear happens once the turn ends, F16):

1. `recycle --json` says `RECYCLE self … runnable`.
2. The supervisor rewrites the registry state sections (as at every transition).
3. It writes the baton (D8) to the path `recycle --baton-path` prints.
4. `supervisor-lock baton --lint --session <id>` exits 0, or the recycle stops here.
5. `supervisor-lock recycle --apply --session <id> --target self` re-checks blockers and the lint, then:
   - writes the marker `recycle/<id>.json` with `applied_at`, `trigger`, `ctx_before`, `baton_path`, `baton_sha`, the
     CLI session id and the transcript path before the clear;
   - appends one line to `recycle.log` and one to the registry's history file;
   - leaves the lock's `skill_seen` **untouched** (see «The skill proof» below).
6. It calls the app's clear on `"self"`. It arms no watcher: the clear kills it (H3 fails) and the scheduled task wakes the
   fresh context (D9).
7. It records the app's answer:
   - `recycle --done self --result queued`: a self-clear only queues until the turn ends (F16);
   - or `--result declined --why <text>`: the marker keeps `declined_at`, and B10 holds for `declined_wait_min`;
   - or `--result error`.

   A refused clear is never retried in the same turn. The turn ends.
8. `cleared_at` is recorded when the clear is **observed**, never on the session's word. The reading is the app record's
   `cliSessionId`: after a clear it is `null` (or a new id) and differs from the `cli_before` the marker kept. The
   SessionStart hook with `source: "clear"` and a fresh marker also counts when it fires. A new transcript does **not**
   count: it appears only when a message arrives (task 0.1), so waiting for it would never see a clear that nobody woke.

**The applying turn must end on the old context without being reopened.** Exactly one Stop is exempt: the owner's first
Stop after it queued its own clear (`--done … --result queued`, D15.24), inside `pickup_deadline_min` of `applied_at`,
and only if its transcript has no user record (typed message or answered dialog) after `applied_at`. For that Stop the hook returns `''` and logs one line. Otherwise any Stop block would reopen the turn on the
big context, and the queued clear would be dropped or paid for: the report block at guard entry (which is when T1
fires), titles, the language check, the missing watcher.

Any later Stop gets the normal gates. A user record after `applied_at` with no `cleared_at` (the record's `cliSessionId` still equals `cli_before`) means the app dropped the
queued clear (F16). The recycle is then marked `not-cleared` at once, at that Stop or at the next detector run, without
waiting for `pickup_deadline_min`; B11 is lifted, and B2/B3 are evaluated again. So a developer who writes during the
recycle gets his answer, and the supervisor cannot end that turn without its watcher.

**The skill proof.** `--apply` does not touch `skill_seen`. Doing so would make the Stop gate (F7: `skill_newer` returns
the skill's mtime when `skill_seen` is missing) block the applying turn itself. The old context would then invoke the
skill again, pay for it, and set `skill_seen` again, so the fresh context would never have to prove anything. Instead,
the Stop gate's skill check treats `skill_seen < cleared_at` as missing. The fresh context is then blocked until it
invokes the skill and runs `beat --skill-seen`, which is the existing proof of the version.

*Rejected: the scheduled task or a helper clears the supervisor.* Only the session itself or its starter may clear it
(F16), and the starter of a supervisor is the developer.

### D8 — The baton: a hand-over delta, never a copy of the registry
The registry stays the single home of the state: objectives, authorisations, sessions, work in flight, decisions,
integration. The baton holds only what exists **only in the conversation**, plus pointers.

```markdown
# Baton — <role> of <project>
| Key | Value |
|---|---|
| role | supervisor |
| project | <name> · lock `<key>` · session `<id>` |
| phase / round | <phase> / <n> |
| registry | `<absolute path>` · updated <ISO8601 from its «actualizado» row> |
| written | <ISO8601> · trigger <T…> · context before <n> |

## Developer's open orders
<!-- each one verbatim, with its time and its state; "none" if none -->

## Next step
<!-- one short paragraph: what the fresh context does first and why -->

## Read first
<!-- the reference files of the current phase; nothing else -->

## Verify on disk before trusting
<!-- one command per line, each with what the registry claims it shows -->

## Only here
<!-- facts learned in the conversation that the registry has no row for; "none" if none -->
```

| Item the brief listed | Where it lives | Why |
|---|---|---|
| role, project, lock, phase, round | baton header (copied from the lock) | the fresh context needs them before it reads anything |
| each objective with its real state | registry «Objetivos» | already there; the baton points to it |
| work in flight with its identifiers | registry «Trabajo en vuelo» | already there; the lint checks that every live item is a row |
| decisions pending | registry «Cola de decisiones», `ask-queue` | already there |
| developer's open orders | **baton** | today they live only in the transcript (F10), and the clear drops it |
| what to read first, what to verify | **baton** | conversation-only knowledge of where the session stood |

- **Size:** at most `baton_max_bytes` (8 192). The lint fails above it.
- **Where:** `baton_path`, a template in the `supervision` piece with `{project}`, `{key}` and `{role}`, for example
  `~/<vault>/<projects folder>/{project}/BATON-{role}.md` in the private override. Empty (the toolkit default) means
  `<registry-dir>/BATON-{role}.md`, which is git-ignored. The toolkit knows no vault and no project; the machine's
  override supplies the path (F13).
- **One file per role and project,** rewritten at each recycle. The previous one is kept as `.prev` for the fall-back.
- **Lint** (`baton --lint`, exit 0 or 1 with one `BATON <finding>` line per problem):
  - every section present;
  - the header's lock, session and phase equal to the lock;
  - size within the limit;
  - written after the registry's last rewrite, and that rewrite at most `baton_registry_max_age_min` (30) old;
  - every live item of B6 present as a «Trabajo en vuelo» row;
  - every developer message of the last 6 h (F10) quoted in «Developer's open orders», or listed there as answered;
  - no section empty except where «none» is written.

*Rejected: the whole state in the baton, in the vault.* Two copies of the state would drift, and the registry is what
`REGISTRY_BIG`, `beat` and the Stop gate already read. *Rejected: no baton, the registry alone.* The developer's open
orders and the next step are not in the registry today, and he asked for a baton through the vault.

### D9 — Pick-up: what the fresh context receives, from whom, in what order
**Who delivers it: the scheduled task, always.** The clear leaves the session with no process, kills its watcher and wakes
nothing (task 0.2), so nobody else can start the fresh context's first turn.

- A new `revive` reason, `recycled`, lists every supervisor whose marker was applied in the last 24 hours, has no
  `picked_up_at` and whose app record has **no CLI session id** (`cliSessionId` is `null`: the clear happened and no
  message has reached the session yet). The scheduled task sends the target's `message`, which carries the revive marker
  and the **whole pick-up order**, so the text does not depend on the hook. It is planned like the other reasons (a retry
  every `REVIVE_RETRY_S`, `REVIVE_MAX_ATTEMPTS` tries). Latency: up to 15 minutes. The recycle only runs when nothing is in
  flight, so a sleeping supervisor for that time is accepted.
- **SessionStart hook on a clear with a fresh marker:** an optimisation only, because nobody observed it (H2). When it
  fires it returns the same text. A clear without a marker (the developer's own clear) keeps today's text (F5).
- A fresh Remote Control state: the clear leaves it off, and the fresh context switches it on again as the first step of
  the pick-up when `remote_control_always` is on. `rc.off_rows` skips a session between its clear and its pick-up for
  `pickup_deadline_min`, so `RCOFF` does not name it meanwhile.
- **Helpers** are not woken (D6).

**Order of the pick-up (supervisor):**

0. If `remote_control_always` is on: `set_remote_control` on `"self"` with enabled true, then
   `supervisor-lock rc --report <id> --state on` (the clear left it off).
1. Invoke the skill. `skill_seen` is older than `cleared_at`, so the Stop gate demands it (D7, «The skill proof»).
2. `beat --session <id> --skill-seen`. This proves the skill version, with the existing check.
3. Read the baton.
4. Read the registry state sections only.
5. Run each line of «Verify on disk before trusting», and write a one-line result per check to the history file.
6. Re-arm the watcher.
7. `recycle --picked-up --session <id>`. It records `picked_up_at` and the first context size after the clear.
8. A tick. Its first report says, in one line, that the session was recycled and from what.

**Fall-back.** Any of these means the pick-up failed:

- no wake delivered and no pick-up recorded within `pickup_deadline_min` of the observed clear (a supervisor only; D6);
- a missing baton, or a baton that fails the lint after the clear;
- a skill invocation that fails.

On a failed pick-up the session follows today's re-entry path (F5: invoke the skill, read the registry, tick). The marker
keeps the old transcript path, so the session may search it with a bounded `grep` for one fact; it never reads it whole.
The developer can bring the old conversation back with the app's «Resume previous session» (F16). The detector reports
`PICKUP-FAILED`, and no new recycle of that session runs until a pick-up succeeds (B11).

### D10 — Which sessions
| Role | Recycled? | By whom | Baton |
|---|---|---|---|
| Supervisor (lock owner) | yes | itself | yes |
| Questions session | yes, first | the supervisor (or itself on message, if H6 fails) | no |
| Closing session | yes, first | the supervisor | no |
| Child the supervisor started | only with `roles` containing `child`, at a verified micro-task boundary: worktree clean or committed and pushed, the micro-task's check passed, nothing in flight | the supervisor, then it sends again the brief with the tasks left | the brief plus `tasks.md` |
| Child the developer started, or any session he drives | never | — | — |
| Sessions of another project | never | — | — |

Default `roles`: `["questions", "closer", "supervisor"]`. Children are off: their normal end is close and archive (F4b),
and the remainder goes to a new child, a subagent or an idle session.

### D11 — Relation to what exists
- **Compaction window:** unchanged. Recycling does not depend on its value. A lower window would bring back compactions
  every few minutes.
- **`reclaim`:** unchanged. It hands the lock to *another* session; recycling keeps the same one.
- **Relief ladder (hung sessions):** unchanged. A hung session is busy (B7) and is never recycled. A relief is a new
  session, a recycle a cleared one.
- **Registry limit (`REGISTRY_BIG`, 20 KB):** unchanged. The baton lint requires a registry rewritten within 30 min, so
  the state is current at each recycle.
- **Account-rotation resume flow:** unchanged. T2 recycles before a rotation, so the resumes that follow land in small
  contexts. When a supervisor is itself woken after a rotation, it clears its idle helpers (D6) before anything sends
  them a notice, and recycles itself at its first safe point if still due.
- **`large-context` (usage-watch):** its default proposal text becomes «Recycle this session (clear it with a baton) or
  compact it». The usage module does not depend on supervision, so the text names no command of it; the machine's
  override may name the command.
- **Paused projects:** B1. Nothing is recycled during a pause; after `project-pause resume` the triggers apply as usual.

### D12 — Configuration
One object `recycle` in `global/config/supervision.json`, read through `settings.py`. A wrong type for any key keeps that
key's default; a wrong `enabled` is off.

```json
"recycle": {
  "enabled": false,
  "roles": ["questions", "closer", "supervisor"],
  "fresh_base_tokens": 135000,
  "pickup_tokens": {"supervisor": 60000, "questions": 20000, "closer": 3000, "child": 10000},
  "min_saving_tokens": {"supervisor": 40000, "questions": 30000, "closer": 30000, "child": 40000},
  "cache_ttl_min": 60,
  "helper_idle_min": 60,
  "rotation_usage_pct": 90,
  "cycle_boundary": true,
  "after_compactions": 2,
  "post_compact_tokens": 150000,
  "max_age_h": 0,
  "declined_wait_min": 120,
  "pickup_deadline_min": 20,
  "max_context_tokens": 200000,
  "stop_blocks_max": 2,
  "baton_path": "",
  "baton_max_bytes": 8192,
  "baton_registry_max_age_min": 30
}
```

The machine's private override turns it on and sets `baton_path` to the vault.

`max_context_tokens` is validated on its own: a number that is a whole non-negative value is taken as it is, **0 turns
T7 off** and any other value (a string, a negative number, `null`, a boolean, a list, a map, a non-finite number) keeps
200 000. It is never routed through a «positive only» helper, which would turn 0 into the default.

### D13 — Commands and exit codes
| Command | Output | Exit |
|---|---|---|
| `recycle [--session S] [--json] [--usage-pct N] [--wait-timeout SECONDS]` | one line per lock session with a due recycle: `RECYCLE <id> <role> <trigger> ctx=<n> saving=<n> runnable` or `… held=<blocker>`; `PICKUP-FAILED <id>`. `--json` also reports, for **every** session of the lock whether due or not, its context, the ceiling in force, the tokens left to it and the trigger that makes it due (D13b) | 0 nothing due · 1 at least one due and runnable · 10 due but all held (5 is taken: `NOT OWNER`) |
| `recycle --wake-text TARGET` | the role text of a recycled helper, to start the supervisor's next message to it; empty (exit 7) when the helper has no fresh marker | 0 · 7 |
| `recycle --baton-path --session S` | the absolute baton path | 0 |
| `baton --lint --session S [--json]` | `BATON-OK` or one `BATON <finding>` per problem | 0 ok · 1 findings |
| `recycle --apply --session S --target T` | `APPLIED <T> …` plus the clear to call | 0 applied · 7 refused (blocker or lint) |
| `recycle --done T --result queued\|cleared\|declined\|error [--why W]` | `DONE`/`DECLINED` (`cleared` only for a target the caller cleared, never for `self`) | 0 |
| `recycle --picked-up --session S` | `PICKED-UP <S> ctx=<n>` | 0 · 7 without a fresh marker |
| `recycle --report [--json] [--days N]` | per recycle: role, trigger, ctx before, first ctx after, mean ctx of the next 20 calls | 0 |

With the option off, `recycle` prints `RECYCLE-OFF` and exits 0 (with `--json`, `{"enabled": false, "max_context_tokens": <value in force>}`), and the other subcommands refuse with 7.

### D13b — What `recycle --json` answers
So a supervisor can answer «what is the ceiling of this session and how far is it» with one command, `recycle --json`
prints `{"enabled", "max_context_tokens", "sessions": [...]}` with one row per session of the lock (owner, questions
session, closing session, and children only when `child` is in `roles`):

| Field | Meaning |
|---|---|
| `session`, `role` | the local id and the role |
| `ctx_now` | the context now (D4 reading), or `null` when it cannot be read |
| `max_context_tokens` | the ceiling in force (0 = T7 off) |
| `tokens_to_ceiling` | `max(0, ceiling − ctx_now)`, or `null` when T7 is off or `ctx_now` is unknown |
| `due` | true when a trigger fired and the saving reaches the minimum |
| `trigger` | the first trigger that fired in the order T1…T7, or `null` |
| `ceiling_trigger` | `T7` when the ceiling alone makes (or, once crossed, would make) the session due, that is, T7 is on, the role is enabled and the saving at the ceiling reaches the role's minimum; `null` otherwise |
| `saving`, `min_saving` | the saving of D4 and the role's minimum |
| `held` | the first blocker, or `null` |
| `runnable` | `due` and not held |
| `no_data` | why `ctx_now` is unknown: `no-transcript`, `unreadable`, `budget` or `no-usage-in-tail`; `null` when read (D15.22) |
| `ctx_partial` | true when the reading started inside the transcript, so older compactions are unknown (D15.22) |

The account's usage percentage for T2 comes from `--usage-pct`, which the supervisor fills from the app's usage tool; the
signals and the gate never see T2 (D3). If task 0.7 finds a usage reading the supervision package can already read, the
flag becomes optional and T2 joins the signals.

### D14 — What the feasibility run changed
Each item follows the branch its «Settles» clause names; none of them is a new design.
1. **Branch B only.** There is no `--after-recycle` and no `PICKUP` watcher line (H3 fails). The `recycled` revive reason
   is the wake (D9).
2. **A clear is observed through the app record** (`cliSessionId` null or different from the marker's `cli_before`), not
   through a new transcript, which does not exist until a message arrives (D7 step 8). A cleared session that was not
   woken has no readable transcript, so it is «not due» until its first turn.
3. **Helpers clear themselves** (H6 fails): the supervisor sends the recycle message and the helper runs the clear on
   itself (D6). The marker is written by `--apply --target <helper>` and the clear call it prints applies only to
   `"self"`.
4. **The role text of a helper rides on the supervisor's next message** (`recycle --wake-text`), because the hook was not
   observed (D6).
5. **Remote Control** is off after a clear: the supervisor's pick-up switches it on again, and `RCOFF` skips a session
   between its clear and its pick-up (D9).
6. **B13** was «client connected», read from `steeredByRemoteClient` of the app record. Replaced by D17.
7. **`--usage-pct` stays required** for T2 (task 0.7): the usage cache of the supervision package holds only a boolean.
8. **`fresh_base_tokens` is 97 000** (task 0.5; recalibrated by D16).
9. **Deploy lock of B5** is not read: the registry rows of type deploy, install, merge or integration decide, because the
   toolkit knows no standard lock file for a project's deploys.
10. **Owner not identified by its children**: B6 counts only descendants of the session's CLI process that are shell
    commands (`bash -c`, `sh -c`) other than its own watcher. MCP servers and the app's helpers are children of the CLI
    process too and would hold every session forever.
11. **The skill proof after a clear uses `skill_seen_at`** (when the owner last read the skill), because `skill_seen` holds
    the skill file's mtime; the clear counts as «not read» when `skill_seen_at` is older than `cleared_at`.
12. **Markers and logs.** A marker keeps only the newest recycle of a session; the history of each lock is
    `<home>/history/<lock key>.log` and the detector's own log `<home>/recycle.log`. `recycle --report` reads the markers
    first and the history log for the older recycles, which then show only role, trigger and context before.
13. **Registry rows are read as text** (section «Trabajo en vuelo (§W)», columns Unidad|Tipo|Dueño|Inicio|Plazo|Última
    señal|Estado): B5 looks at the types deploy, install, merge and integration, B6 at heavy, cloud, suite, test, build,
    e2e and compile rows owned by the session, and B9 at an unfinished «cierre» row of the closing session. A row whose
    state starts with a final word (hecho, ok, failed, cancelled…) is finished.
14. **Children and the registry check.** «The check of its last micro-task is recorded as passed» has no machine-readable
    form in the registry, so it is not enforced by code: a child is applied only when the worktree is clean, the branch is
    pushed (when the project has a remote; a branch never pushed counts as unpushed), the child is idle and B1–B13 hold.
    The supervisor's skill text asks it to look at the registry before applying; the code does not.
15. **Signals fire on runnable only.** `RECYCLE` is announced when a recycle is due and no blocker holds, once per session,
    trigger and episode (`announce_once`, 24 h memory). A recycle held by a blocker is not announced, so one whose
    context drops below the ceiling before the blocker lifts is never signalled; the next crossing is a new episode.
16. **The Stop block** counts per session, trigger and episode in the detector's own state and is placed after the
    developer, cut and titles blocks; a held recycle never blocks.
17. **The helper pick-up text is delivered once**: `recycle --wake-text` marks the marker picked up, a second call exits 7.
18. **The `recycled` revive entry** keys on `cleared_at`, takes precedence over `dead`, `stalled`, `paused-limit` and
    `unattended` for that lock, stops at the pick-up or after three notices, and is never planned in a paused project.
19. **The SessionStart pick-up text is an optimisation only**: no trace shows that hook firing after a clear, so the same
    text always travels in the revive message.

### D15 — What the independent review changed (2026-12-05)
An independent read-only review found twelve defects; these are the decisions taken to fix them (tasks 10.x).

20. **The asking command is not in flight** (defect 1). The Bash tool runs every command of a session as
    `/bin/bash -c source <snapshot> … eval '<command>'`, a direct child of the session's CLI process (observed on this
    machine), and the Stop hook runs as a shell child of the same process. B6 and the baton lint therefore skip this
    process and all its ancestors when they walk the CLI's shell children; any other shell child still counts.
21. **A running subagent is read from its meta file** (defect 6). The Agent tool answers at once for a background
    subagent («Async agent launched successfully»), so a `tool_use` without its result no longer shows it. Observed on this
    machine: each subagent of a session has `<transcripts>/<cli id>/subagents/agent-<id>.meta.json` and `.jsonl`; the meta
    gets `"finished": true` when the subagent stops, foreground or background (776 of 800 recent metas had it). The 24 without
    it were almost all left by processes that a restart killed: subagents run inside the CLI process, so a meta last written
    before the session's current process started (`startedAt` of its CLI session file) is dead, and a session with no live
    process runs none. B6 and the baton lint count every unfinished meta written by the current process. The task
    notification in the parent transcript is not used: it is an `attachment` record that the tail readers skip, and the
    meta says the same thing.

22. **The context is read from the end, with a byte cap and a disk cache** (defect 2). A transcript reaches 1 GB and the
    Stop hook has 10 s, so `ctxread` never scans from byte 0: a cold read takes the last 4 MB (aligned to the next line),
    and its result is kept in `<supervisor home>/ctxcache/<digest>.json` with the offset reached, the inode and a digest
    of the 256 bytes before that offset; the next read of any process (the hook, `wait`, `recycle`) only scans what was
    appended, unless more than 4 MB were, when it reads the new tail. Compactions before a cold window are unknown
    (`ctx_partial`); an unknown compaction can only make T4/T5 fire later, never sooner, which is the safe side. A
    compaction is counted at the stamp of its `compact_boundary` record, not at its summary's (the app sets that to the
    time of what it summarizes): change `count-compactions-at-their-real-time`; the T4/T5 episode key is still the
    summary's stamp. A reading that fails says why in its row (`no_data`: `no-transcript`, `unreadable`, `budget`, `no-usage-in-tail`) and
    the text report prints `NO-DATA <session> <role> <reason>` for the two that are faults. The Stop hook's recycle
    block evaluates only the session that stops (no census, only its app record) and takes the other sessions' verdicts
    from the last full evaluation (stored per session, trusted for 10 minutes and dropped once an apply follows it):
    their transcripts are read by `wait` every two minutes, never by the hook. `--apply` re-evaluates in full, so a stale
    stored verdict can at most cost one refused apply. Measured: a cold read of a 300 MB transcript, 0.03 s and 4 MB; the
    Stop block with twelve 300 MB sessions, 0.1 s, opening only its own transcript.

23. **B2 is the short threshold only** (defect 5). B2 used the ask gate's presence, which with `dialog_presence_min:
    no-limit` counts one answered dialog for as long as the session lives, so a supervisor whose developer once answered a
    dialog could never be recycled. B2 now holds only while the newest genuine developer input in the session (a typed
    message or an answered dialog) is under `fresh_min` minutes old, the same threshold the ask gate uses for «he is
    driving this session». A message he left unanswered is B3, whatever its age, so no order is lost by the shorter B2.

24. **The exemption needs the queued clear; a recycle that never happened fails by itself** (defects 3 and 11). The
    review's case: `--apply` ran, but `clear_session` was never called, or failed without `--done error`; the exempt Stop
    let the supervisor end its turn with no watcher, B11 held for 24 h and nothing woke it. Of the two ways the brief
    allowed, the exemption is limited to what the clear needs, rather than demanding the watcher before `--apply`: a
    watcher armed before the clear would be a background task of the old context that the clear may or may not kill,
    which nobody has observed, while the queued clear is something the session itself records. So the one exempt Stop
    is the first after `--done … --result queued` (written after the app accepted `clear_session`), inside
    `pickup_deadline_min` of the apply; a Stop with no queued clear gets every gate, the missing watcher included, and so
    does a helper whose recycle message has not arrived yet (defect 11). For the clear the app accepts and then drops in
    silence: `pickup_deadline_min` after the apply with neither a clear nor a pick-up, the detector writes `expired_at`,
    re-arms the trigger episodes and lifts B11; `wait` prints `RECYCLE-EXPIRED <id> <role> applied=<HH:MM>` once (a
    helper's, to its supervisor), and the revival task names a supervisor with an expired recycle and no watcher running
    (reason `recycled`, plain line `RECYCLE-EXPIRED`), with the order to re-arm its watcher, until one runs. A clear
    observed after the expiry still counts: `expired_at` is dropped and the pick-up follows as usual.

25. **A cleared helper is owed its role text until it is delivered after the clear** (defect 4). The requirement said the
    supervisor SHALL start its next message with `--wake-text`'s text, but nothing detected, signalled or enforced it, and
    the hook branch needed `source: "clear"`, which nobody has observed (0.3). The text is now a debt with a state: from
    the observed clear until it is delivered after that clear. Delivered means printed by `--wake-text` or returned by the
    SessionStart hook, which now also answers on `startup`, `resume` and `compact` while the debt stands (the helper's
    record and marker say whether it was cleared; the hook source does not matter), and marks the marker picked up. A text
    printed before the clear is not a delivery (it dies with the old context): it is printed once for that context and
    once more after the clear. The debt has a detector field (`role_text_due`; such a helper is not due for a new recycle,
    because what would be read is its old transcript), a signal (`ROLE-TEXT` in `recycle`, which exits 1; `RECYCLE-ROLE` in
    `wait`, once per clear, also from a guard watcher), a gate (the owner's Stop, at most `stop_blocks_max` times per helper
    and clear, before the recycle block) and the order in the output of `--apply --target <helper>`. The Stop block and
    `wait` read app records and markers only, never a helper's transcript (D15.22).

26. **The pick-up notice is for a supervisor nobody woke** (defect 7). `recycled_supervisors` listed every cleared
    supervisor without a confirmed pick-up, so a session that the wake had already reached (its record shows a CLI session
    again) and that had not yet run `--picked-up` got the pick-up text again every 15 minutes, up to three times, in a
    context that was already awake. It now lists only a cleared supervisor whose app record shows no CLI session id, which
    is what the requirement's «Already woken» scenario says. A session that is woken and later loses its process is named
    again. An expired recycle keeps its own rule (D15.24: no watcher of it runs), because there the old CLI session stays.

27. **The baton is named at every re-entry of a cleared owner** (defect 8). After a clear the Stop block that asks for the
    skill said nothing about the baton, so a supervisor woken first by a message of another session followed the plain
    re-entry and ignored its open orders until the scheduled task's notice arrived (up to 15 minutes, and it stops once the
    wake reached it, D15.26). Two changes, both read from the marker and the app record only: (a) while the clear was
    observed in the last 24 hours and the pick-up is not confirmed, each Stop block that asks the owner to load the skill
    ends with the baton path, the order to read it before going on and the `--picked-up` command; (b) the owner's
    SessionStart returns the pick-up order on `startup`, `resume` and `compact` too while the clear was observed less than
    `pickup_deadline_min` ago, not only on `clear` (the source nobody has observed after a clear, 0.3), and observes the
    clear itself when no detector ran since. The pick-up order already begins with the skill, so nothing is asked twice.

28. **`--json` off says why, and the ceiling is at the top** (defect 9). With the option off `--json` printed
    `{"enabled": false, "sessions": []}`: neither the `RECYCLE-OFF` line of the «Wrong type» scenario nor the ceiling. It
    now prints that line on stderr (stdout stays a document) and the document carries `off: "RECYCLE-OFF"` and the
    `max_context_tokens` in force; with the option on the document carries `max_context_tokens` at its top too (D13b),
    besides in every row.

29. **A held crossing is not signalled; the scenario was wrong, not the code** (defect 10). The «One episode per
    crossing» scenario had `wait` exit with a `RECYCLE … T7` line for a crossing held by B2, while D14.15 and the code
    signal a recycle only when it is runnable, and D3 said both things. The decision kept is D14.15, the later and reasoned
    one: a held recycle wakes the supervisor for nothing it can do, on the big context the recycle wants to get rid of, and
    the Stop gate never blocks for a held recycle either. The scenario now says that `wait` does not exit while the
    crossing is held, a second one covers the two runnable crossings, and D3 agrees.

30. **The block for the owner starts with the registry** (defect 12). The Stop block told the supervisor to write the
    baton, lint it and apply, without the first step of D7 (rewrite the registry's state sections), so a supervisor that
    followed only the block met `baton-older-than-registry` or `registry-stale` in the lint and lost one of its
    `stop_blocks_max` blocks. The block now lists the three steps in the order of D7: registry, baton and its lint, apply.

### D16 — Calibration of the fresh-context estimate (task 9.3, 2026-12-29)
Measured on the machine over 10 days with `recycle --report --days 10` and the `picked-up` lines of the history logs:

| Figure (medians) | Measured | Samples | Range | Old estimate | New estimate |
|---|---|---|---|---|---|
| First call after a clear, all roles | 135 691 | 12 | 127 466–164 288 | 97 000 (base) | 135 000 (base) |
| First call, supervisors | 134 728 | 7 | 127 466–164 288 | | |
| First call, questions sessions | 136 655 | 5 | 128 245–163 957 | | |
| Supervisor once reloaded (at `--picked-up`) | 194 240 | 15 | 167 136–281 942 | 117 000 | 195 000 |
| Questions session once reloaded | 156 364 | 4 | 138 557–176 225 | 100 000 | 155 000 |
| Closing session once reloaded | 146 263 | 1 | | 100 000 | 138 000 |

`fresh_base_tokens` is 135 000; `pickup_tokens` is the reload minus that base: supervisor 60 000, questions 20 000. The
closer keeps 3 000 (the new base alone brings it within 6 % of its single sample) and the child keeps 10 000 (never
measured). The cache lifetime of task 0.7 stays at 60 minutes.

**Consequence.** `min_saving_tokens` and `max_context_tokens` do not change, so a session with no reload measurement is
due only from 235 000 (supervisor), 185 000 (questions, child) or 168 000 (closer). The ceiling of 200 000 alone no
longer makes an unmeasured supervisor due: clearing it at 200 000 would reload it at about 195 000. A session measured
at its last recycle already behaved like this (D4).

### D17 — What observing real clears changed (2026-12-29)

1. **B13 is the app's own rule, not «a client is connected».** Read in the app bundle (ASAR of the installed desktop app):
   - a self-clear is refused with `remote_control` only when the session may not rewrite its history, which is exactly
     `remoteControlSpawn` present without `detachedAt`; the clear of a child uses the same test;
   - `steeredByRemoteClient` is who steered last: it defaults to that same test, a remote or peer prompt sets it, and only
     a person in the app resets it (turning Remote Control off). It outlives the client, so a session once steered
     remotely was never recycled again;
   - no field says that a client is connected now: none in the bundle's session record, in the app records surveyed or in
     the CLI session files.

   So B13 holds a session started from Remote Control and not detached, and nothing else. Not observed: a clear while a
   client is connected; the app's refusal, if any, is then what stops it. B14 and B15 are unchanged.
2. **A clear is recognised by the CLI session id, never by `source`.** The hook says `startup` after the app's clear, and
   the app record still holds the old id, or none, while it runs. The hook takes the id it runs under as the record's
   `cliSessionId` when it observes a clear: another one than the marker kept is the clear, the same one is an ordinary
   restart, and a subagent (`agent_id`) never reaches it. A helper is found through the CLI's own session file
   (`sessionId`, `hostSessionId`), which names it from the start; before this it was looked up by the app record alone
   and got its role text in 0 of 12 starts after a clear. No 2 s retry. The `source == "clear"` branch that empties the
   evidence of the skills read needs no substitute: that evidence is keyed by the CLI session id, so a new id starts empty.
3. **The recycle message says what a decline is.** A questions session declined 5 recycles citing Remote Control without
   calling `clear_session`. Both orders now say that the clear works with Remote Control on and that only a refusal of the
   call by the app is a decline.
4. **The account-switch SessionStart hook** overran its 10 s (18 of 64 starts after a clear): it parsed every app record
   of the active account (thousands, hundreds of MB; 9.8 s measured on a cold read) to know whether the session was a
   run of one of its own tasks, also with nothing to hand out. It now returns before that when no switch is pending, and
   parses only the records that name the session (0.3 s).

## Risks / Trade-offs

- **Lost context.** Something known only in the conversation is not in the baton or the registry.
  - Mitigated by the lint (open orders, in-flight rows), the blockers (nothing in flight, no unanswered message) and the
    fall-back (old transcript searchable, «Resume previous session»).
  - Residual: a subtle judgement held only in the conversation. Accepted; the registry is already the declared memory.
- **A clear dropped by the app** (a message arrived first). The marker stays fresh with no clear observed. The detector
  sees the app record's `cliSessionId` unchanged after `pickup_deadline_min`, treats the recycle as not done
  (`expired_at`, D15.24) and re-evaluates; `wait` and the revival task say so.
  No double clear can happen, because B11 holds while the marker is fresh.
- **Wake latency, branch B.** Up to 15 minutes of a sleeping supervisor. Accepted: the recycle only runs when nothing is
  in flight.
- **Privacy.** The baton quotes the developer. It is written only to the private override path or the git-ignored
  registry directory. Tests use synthetic text.
- **Dialog presence lost.** With `dialog_presence_min: no-limit`, an answered dialog counts as presence for as long as the
  session exists; after a clear the transcript no longer shows it. Accepted: B2 already prevents a clear while the
  developer is writing (`fresh_min`), and after his absence the next dialog he answers restores it.
- **Stop-gate noise.** At most `stop_blocks_max` blocks per session and trigger episode, then only the signal and the
  scheduled task.

## Rollback

`recycle.enabled: false` in the private override. The detector prints `RECYCLE-OFF`; no signal, block, revive reason or
hook branch fires. Fresh markers on disk are ignored (the SessionStart branch checks the option first), so every session
behaves as today. A recycled session is not rolled back; the developer can resume its previous conversation in the app.

## Verification

- Feasibility first (tasks 0.x). Every HYPOTHESIS requirement names its task. A failed test switches to the branch the
  task names.
- Unit tests for each trigger, each blocker, the lint, the hook branches and the revive reason. A mutation of each rule
  makes a test fail. Self-test checks for the CLI contract. All in a temporary `HOME`.
- Production verification with usage-watch (task 9.x): cold-write tokens at wake and tokens per call, before and after,
  for helpers and for supervisors, over comparable windows.
