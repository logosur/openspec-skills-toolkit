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
| H1 | A self-clear changes the CLI session id, and the records of F6 follow before SessionStart fires | HYPOTHESIS | task 0.3 |
| H2 | SessionStart fires on an app clear with `source: "clear"` | HYPOTHESIS (Claude Code documents `clear`; the app's clear is not observed) | task 0.3 |
| H3 | A background job of the session (the watcher) survives a self-clear and its exit wakes the fresh context | UNKNOWN | task 0.2 |
| H4 | A session with Remote Control on but no client connected can be cleared | UNKNOWN | task 0.1 |
| H5 | After a clear, only the skills invoked again are attached; nothing of the old conversation is re-attached | HYPOTHESIS (F16 says «nothing carries over») | task 0.5 |
| H6 | The app still treats the supervisor as the starter of a questions session after `DETACH` moved it to the top level | UNKNOWN | task 0.6 |
| H7 | The app's prompt cache lifetime for these sessions is 5 min or 1 h | UNKNOWN (usage-watch records `cw5` and `cw1h` separately) | task 0.7 |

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

T1 and T2 are the ones the measurement points to. T4 and T5 catch a busy session that never idles. T6 is off, because age
alone predicts no cost. A trigger fires once per *episode*: T1 per idle stretch, T2 per usage window, T3 per cycle, T4 and
T5 per compaction, T6 per day. The Stop gate counts its blocks per episode.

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
- `fresh = fresh_base_tokens + pickup_tokens[role]`
- `saving = ctx_now − fresh`, where `ctx_now` is the context of the session's newest main-chain assistant call
  (`input + cache_creation + cache_read` of its `usage`), read from its transcript tail. Supervision does not import
  usage-watch (F13), so it does this small read itself.
- The recycle is due only if `saving ≥ min_saving_tokens[role]`.

| Key | Default | Source of the default |
|---|---|---|
| `fresh_base_tokens` | 90 000 | M1: fixed base 90 000 |
| `pickup_tokens` | supervisor 20 000, questions 3 000, closer 3 000, child 10 000 | INFERENCE: skill core ≤ 17 500 chars, one reference, baton ≤ 8 KB, registry state ≤ 20 KB; helpers get one role text |
| `min_saving_tokens` | supervisor 40 000, questions 30 000, closer 30 000, child 40 000 | M2: helpers woke at 135 000–293 000, supervisors at 150 000–290 000; with these values a helper above ~123 000 and a supervisor above ~150 000 are due, which covers every measured case |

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
| B2 | The developer drives the session | `ask_gate.developer_present` within `presence_min` (dialog presence included when its option is on) |
| B3 | An unanswered developer message | `developer.developer_messages` newer than the session's last assistant turn end |
| B4 | A merge, rebase, cherry-pick or revert in progress in any checkout of the project | git state files (`MERGE_HEAD`, `rebase-merge/`, `rebase-apply/`, `CHERRY_PICK_HEAD`, `REVERT_HEAD`) |
| B5 | A deploy or install under way | a «Trabajo en vuelo» row of the registry of type deploy, install, merge or integration not in a final state; the project's deploy lock held (`flock` file named in the project's runbook, when the registry names it) |
| B6 | Work in flight that reports back to the session | live child processes of the session's CLI process other than its own watcher (`supervisor-lock wait --owner <id>` for the owner, `supervisor-lock wait-closer` for the closing session); a subagent `tool_use` without its `tool_result` in the transcript tail; a heavy job or cloud run of the project waited by this session (a «Trabajo en vuelo» row whose owner is the session and whose state is not final) |
| B7 | The session is busy | census `status == busy` |
| B8 | Questions session: an open dialog, or queue items `asked` to it | an `AskUserQuestion` without result in its tail; `ask-queue` items in state `asked` with `to == session` |
| B9 | Closing session: busy, or a candidate it took and has not finished | census status; the closer's assigned CLOSABLE rows not in a final state |
| B10 | The app refused a clear of this session less than `declined_wait_min` ago | the marker's `declined_at` |
| B11 | A previous recycle not picked up yet | a marker with `applied_at` and no `picked_up_at` |
| B12 | The clearer may not clear it: not itself and not a session it started; or a child the developer started | app record of the target (`started_by`, or the lock's own record of which sessions it opened) |
| B13 | Remote Control on (only if task 0.1 shows the clear is refused without a client too; otherwise only «client connected») | `get_session` of the target |

A blocker found at Stop never blocks the turn: it only means «not now». The detector names the first blocker it found.

### D6 — Helpers first: the supervisor clears its idle questions and closing sessions
They are the purest case (M2: 98 % of their cost at a wake was old conversation), and their state is on disk: the ask
queue for the questions session, `closable` and the registry's «Cierres» for the closing session.

- **Who clears:** the supervisor, with the app's clear on a session it started (F16). If H6 fails for the questions
  session, the supervisor sends it the recycle text by message instead (same project, allowed), and it clears itself at
  its turn end.
- **No baton, no wake.** The next notice the helper gets lands in a small context. The SessionStart hook (or, if H2
  fails, the first lines of that notice) gives it its role text:
  - who it is, and for which lock;
  - where its state lives;
  - **where its brief is.** Today a helper knows its job from the supervisor's first message, and the clear drops it. The
    role text names the file and section of the supervision skill that hold the brief the supervisor uses to open it
    (`reference/f5-decisiones.md`, «La sesión de preguntas»; `reference/f4b-cierre-de-sesiones.md`, the closing
    session's brief), and tells the helper to read it first.
  - **For the closing session, re-arm `wait-closer`.** Its next useful wake depends on that watcher, and whether a
    watcher survives a clear is unknown (H3).
- **Never** with B8 or B9. A cleared questions session would lose the open dialog (the same loss `account-switch` 4c works
  around after a switch).

*Rejected: helpers recycle themselves on a timer.* They have no watcher of their own for that, and the rule would live in
two places.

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
6. It arms its watcher with `--after-recycle` (D9), when branch A applies, and calls the app's clear on `"self"`.
7. It records the app's answer:
   - `recycle --done self --result queued`: a self-clear only queues until the turn ends (F16);
   - or `--result declined --why <text>`: the marker keeps `declined_at`, and B10 holds for `declined_wait_min`;
   - or `--result error`.

   A refused clear is never retried in the same turn. The turn ends.
8. `cleared_at` is recorded when the clear is **observed**, never on the session's word. Either the SessionStart hook
   fires with `source: "clear"` and a fresh marker, or the detector sees a new transcript or a new CLI id for the session.
   For a helper or a child, `--done <id> --result cleared` is valid, because the starter's clear of an idle session is
   immediate; observation still sets `cleared_at`.

**The applying turn must end on the old context without being reopened.** Exactly one Stop is exempt: the owner's first
Stop after `applied_at`, and only if its transcript has no user record (typed message or answered dialog) after
`applied_at`. For that Stop the hook returns `''` and logs one line. Otherwise any Stop block would reopen the turn on the
big context, and the queued clear would be dropped or paid for: the report block at guard entry (which is when T1
fires), titles, the language check, the missing watcher.

Any later Stop gets the normal gates. A user record after `applied_at` with no `cleared_at` means the app dropped the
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
**Who delivers it.** Two paths, so that one failing never leaves the session asleep:

- **SessionStart hook on a clear with a fresh marker.** A marker counts as fresh when `applied_at` is less than
  `pickup_deadline_min` old and there is no `picked_up_at`.
  - Supervisor: the pick-up text.
  - Helper: its role text.
  - A clear without a marker (the developer's own clear) keeps today's text (F5).
  - Depends on H1 and H2.
- **The first wake.**
  - **Branch A, H3 holds:** the watcher armed with `--after-recycle` exits `PICKUP <id>` as soon as it sees the clear
    (a new transcript or a new CLI id), and its exit starts the first turn.
  - **Branch B, H3 fails:** the applying turn already ends without a watcher, under the Stop exemption of D7. A new
    `revive` reason, `recycled`, lists every supervisor with a fresh marker, a cleared transcript and no turn since. The
    scheduled task sends the pick-up text with the revive marker; latency ≤ 15 minutes.
  - **Helpers** need no wake (D6).

**Order of the pick-up (supervisor):**

1. Invoke the skill. `skill_seen` is older than `cleared_at`, so the Stop gate demands it (D7, «The skill proof»).
2. `beat --session <id> --skill-seen`. This proves the skill version, with the existing check.
3. Read the baton.
4. Read the registry state sections only.
5. Run each line of «Verify on disk before trusting», and write a one-line result per check to the history file.
6. Re-arm the watcher.
7. `recycle --picked-up --session <id>`. It records `picked_up_at` and the first context size after the clear.
8. A tick. Its first report says, in one line, that the session was recycled and from what.

**Fall-back.** Any of these means the pick-up failed:

- no hook text and no wake within `pickup_deadline_min`;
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
  "fresh_base_tokens": 90000,
  "pickup_tokens": {"supervisor": 20000, "questions": 3000, "closer": 3000, "child": 10000},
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
  "stop_blocks_max": 2,
  "baton_path": "",
  "baton_max_bytes": 8192,
  "baton_registry_max_age_min": 30
}
```

The machine's private override turns it on and sets `baton_path` to the vault.

### D13 — Commands and exit codes
| Command | Output | Exit |
|---|---|---|
| `recycle [--session S] [--json] [--usage-pct N]` | one line per lock session with a due recycle: `RECYCLE <id> <role> <trigger> ctx=<n> saving=<n> runnable` or `… held=<blocker>`; `PICKUP-FAILED <id>` | 0 nothing due · 1 at least one due and runnable · 10 due but all held (5 is taken: `NOT OWNER`) |
| `recycle --baton-path --session S` | the absolute baton path | 0 |
| `baton --lint --session S [--json]` | `BATON-OK` or one `BATON <finding>` per problem | 0 ok · 1 findings |
| `recycle --apply --session S --target T` | `APPLIED <T> …` plus the clear to call | 0 applied · 7 refused (blocker or lint) |
| `recycle --done T --result queued\|cleared\|declined\|error [--why W]` | `DONE`/`DECLINED` (`cleared` only for a target the caller cleared, never for `self`) | 0 |
| `recycle --picked-up --session S` | `PICKED-UP <S> ctx=<n>` | 0 · 7 without a fresh marker |
| `recycle --report [--json] [--days N]` | per recycle: role, trigger, ctx before, first ctx after, mean ctx of the next 20 calls | 0 |

With the option off, `recycle` prints `RECYCLE-OFF` and exits 0, and the other subcommands refuse with 7.

The account's usage percentage for T2 comes from `--usage-pct`, which the supervisor fills from the app's usage tool; the
signals and the gate never see T2 (D3). If task 0.7 finds a usage reading the supervision package can already read, the
flag becomes optional and T2 joins the signals.

## Risks / Trade-offs

- **Lost context.** Something known only in the conversation is not in the baton or the registry.
  - Mitigated by the lint (open orders, in-flight rows), the blockers (nothing in flight, no unanswered message) and the
    fall-back (old transcript searchable, «Resume previous session»).
  - Residual: a subtle judgement held only in the conversation. Accepted; the registry is already the declared memory.
- **A clear dropped by the app** (a message arrived first). The marker stays fresh with no clear observed. The detector
  sees no new transcript after `pickup_deadline_min`, treats the recycle as not done, clears the marker and re-evaluates.
  No double clear can happen, because B11 holds while the marker is fresh.
- **Wake latency, branch B.** Up to 15 minutes of a sleeping supervisor. Accepted: the recycle only runs when nothing is
  in flight. Branch A removes it.
- **Privacy.** The baton quotes the developer. It is written only to the private override path or the git-ignored
  registry directory. Tests use synthetic text.
- **Dialog presence lost.** With `dialog_presence_min: no-limit`, an answered dialog counts as presence for as long as the
  session exists; after a clear the transcript no longer shows it. Accepted: B2 already prevents a clear while the
  developer is present, and after his absence the next dialog he answers restores it.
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
