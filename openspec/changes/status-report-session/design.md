# Design — status-report-session

## Context

Labels: **FACT** read in the code or measured; **INFERENCE** follows from facts; **HYPOTHESIS** a task 0.x settles;
**UNKNOWN** nobody has observed it yet. Measurements are in `evidence/diagnosis.md` (M1–M5).

| # | Statement | Label | Evidence |
|---|---|---|---|
| F1 | 9 of the 10 supervision locks of active projects have no reports session; the toolkit has no command, lock field, config key, skill text or spec for one | FACT | M1, M3 |
| F2 | The one project that has it keeps it as its own rule and script; its supervisor must remember to check it | FACT | M2 |
| F3 | Its delivery is a background wait inside the reports session; an account switch killed it and nothing resumed it | FACT | M5 |
| F4 | Its report is deterministic (a script) but 10 013 characters, with objective bullets up to 2 321 characters | FACT | M2 |
| F5 | A supervisor can open a session only in a turn the developer started; the app refuses `start_session` otherwise | FACT | `SKILL.md`, «Abrir sesiones y permisos» |
| F6 | The questions session has a detector and a hint (`beat` stderr, hourly desktop notice) but no watcher signal and no gate; one active lock lacks it today | FACT | M4, `lock.no_mailbox_hint`, `watchdog.warn_no_mailbox` |
| F7 | The app task `reanimar-supervisoras` runs every 15 min in each account, runs `supervisor-lock revive --json` and sends each target exactly its planned `message`; the cross-project message gate lets the revive marker through only for a session that plan named in the last `supervisor_revive_valid_s` (1 800 s) with that exact text | FACT | `global/scheduled-tasks/reanimar-supervisoras/SKILL.md`, `revival.cmd_revive`, `cross-project-message-gate` `supervisor_revive` |
| F8 | Only the app can start a session that has no process; a message from the task does that | FACT | `revival.py` module comment |
| F9 | The watchdog runs every 5 min as a systemd user timer (`supervisor-lock watchdog --notify --nudge`), outside every session, and skips paused projects | FACT | `global/systemd/supervisor-watchdog.timer.in`, `watchdog.cmd_watchdog` |
| F10 | `revive` holds every wake while the account has no usage, in the provider-fallback mode and on a standby machine | FACT | `revival.cmd_revive` |
| F11 | Transcript readers already treat a message sent by another session (`<cross-session-message`, «Another Claude session sent a message») as automatic, never as the developer's input | FACT | `human_turns.py` lines 65–66 |
| F12 | The census and the closable logic skip the owner, `mailbox` and `closer` (`census.py` `mine`, `closing.is_helper_row`); the watcher hides the questions and closing sessions only through the `--exclude` flags the skill tells the supervisor to pass | FACT | `census.py`, `closing.py`, `vigilancia.md` §W |
| F13 | The supervision piece's titles are templates with `{project}` and folded-substring recognition lists (`questions_session_titles`, `closer_session_titles`) | FACT | `settings.py` |
| F14 | Another project already uses a working session whose title contains «sesión de informes» for unrelated work | FACT | the developer's vault, decisions of that project (anonymised) |
| F15 | `session-recycling` (not merged) clears idle helper sessions without a baton, chosen by role (`recycle.roles`: `supervisor`, `questions`, `closer`, `child`; no `reports`), off by default | FACT | `git show origin/feature/session-recycling:openspec/changes/session-recycling/design.md` D6, D10, D12 |
| F16 | A cold wake costs about the context size in cache writes; a fresh session's fixed base is about 90 000 tokens; on the default model 100 000 tokens of cache write cost 0.40 units, about 0.07 of a plan point | FACT | `session-recycling` evidence M1, M2 |
| F17 | The core `SKILL.md` is 13 746 characters today; `skill-lint` caps it at 17 500 | FACT | `wc`, `SKILL.md` «Núcleo y referencias» |
| H1 | `start_session` works in a turn the developer opened even after a Stop-hook block reopened that turn | UNKNOWN | task 0.1 |
| H2 | The app shows a long message from another session in full in the receiving session | UNKNOWN | task 0.2 |
| H3 | A supervisor can `clear_session` a reports session that the developer started | UNKNOWN | task 0.3 (only if a supervisor were to clear it) |

## Goals / Non-Goals

**Goals**

- Every live supervision lock of an active project has a reports session, or the gap is detected, signalled and gated,
  and the report reaches the developer anyway.
- Three reports a day by default, at configured fixed times, each produced by code from the real state, the same shape
  every time, short and in plain language, with the objectives first.
- No report depends on a session remembering to do something, on a process staying alive, or on a model writing it.
- A full reports session gets a fresh context through its own rotation; `session-recycling` does not cover it.
- Agnostic: nothing of any project in the toolkit; a project adds its own sections through its override.

**Non-goals**

- Changing the supervisor's own `parte` (`vigilancia.md`): the report adds to it, it does not replace it.
- Back-filling reports for slots a pause, a fallback episode or a standby machine skipped.
- Migrating any real project (described in D15, executed by that project's own supervisor later).
- Sending reports outside the app (mail, chat). A desktop notification is only the last rung of the ladder (D9).

## Decisions

### D1 — One reports session per supervision lock, recognised by the lock first and by title second

- **One per lock**, like the questions and closing sessions: a repository with declared subprojects has one per scope,
  titled with the scoped project name (`settings.scoped_project`). *Rejected: one per repository.* The objectives,
  registry and questions are per lock; one report for several locks would mix scopes that have different supervisors.
- **Lock field `reports`** (its `local_…` id), set by `beat --reports <id>`. Recognition order: the lock field, then the
  title within the lock's scope (as `closing.is_mailbox_row` does).
- **Title:** `reports_session_title`, default `Informes de la supervisión de {project}`. Recognition list
  `reports_session_titles`, default `["informes de la supervisión"]`. *Rejected: «sesión de informes».* F14: another
  project uses that phrase for a working session, which would then be taken for a helper and skipped by the census.
- **Model and effort:** the Messenger row of `rules/modelo-por-rol.md` (cheapest, low effort), which gets the reports
  session in its description.
- **Helper row:** never closed, never archived while registered, never counted as project work, never a `TURN`,
  `STATUS`, `ALLIDLE`, `NOWAKE`, `IDLE`, `HUNG`, `HANDOFF` or `CLOSABLE` subject, with or without `--exclude` (F12: the
  watcher hides it by itself, so no new flag is needed in the skill's `wait` line). Its delivery is watched by D9.
- **Top level** in the sidebar, like the questions session, so its turns never surface in the supervisor's window; the
  `DETACH` line and the self-detach rule of `questions-session-top-level` extend to the role.
- **Remote Control:** with `remote_control_always` on, the role joins the sessions `rc` lists, so the developer reads the
  reports from the phone.

### D2 — On by default

The piece ships `reports.enabled: true`. *Why:* the feature only produces and shows information; it stops, retries or
requeues nothing, which is the line the toolkit draws between controls that are on by default (detect and inform) and
those that ship off (act on work). The supervision module is opt-in already and opens a questions and a closing session
unconditionally; a third helper is the same kind of cost. A machine that does not want it sets `enabled: false` in its
private override. *Rejected: off by default, like `remote_control_always`.* That is exactly how this order stayed void:
a machine that forgets the override gets nothing, and nothing says so.

### D3 — Reports are generated by the machine, never by a session

- `report --ensure` generates every slot that is due and not yet generated, for one lock or (`--all`) every lock of an
  active project, and prints `GENERATED <key> <slot>` per file written. It is idempotent: a `flock` on
  `<home>/reports/<key>/.lock`, and an existing slot file is never rewritten.
- Three callers, so no single one is a point of failure: the watchdog timer (F9, every 5 min, `--all`), the supervisor's
  watcher (`wait`, each poll of `reports_poll_s`, 60 s, its own lock), and `beat` (its own lock). Each swallows its
  errors into `report-errors.log`; a failure never changes their output contract or exit code.
- A slot is **due** from its instant until the next slot's instant. A slot not generated within `generate_grace_min` (15)
  of its instant is **missed** (D12 says how it is reported). *Why 15:* three watchdog periods.
- *Rejected: the reports session generates (project A's `--wait-next`).* F3: it dies with the process, and it spends a
  model turn just to produce data.

### D4 — Determinism: collect once, render purely, verify on demand

- `collect(lock, now)` reads the sources (D5) and writes a **snapshot**: one JSON document, keys sorted, with
  `collected_at`, the slot, and only the values the template prints.
- `render(snapshot)` is a pure function: no clock, no environment, no file access, no locale; fixed Spanish strings;
  numbers and dates formatted by the module's own helpers in the configured time zone (`reports.timezone`, empty = the
  machine's local zone, through `zoneinfo`).
- Each slot keeps `<slot>.json` (snapshot) and `<slot>.md` (render) under `<home>/reports/<key>/`, plus `state.json`.
  Retention `keep_days` (14).
- `report --verify <slot>` re-renders the stored snapshot and exits 0 if the bytes equal the stored `.md`, 1 otherwise.
- «Nobody rewrites it» is enforced at delivery: what the developer sees must equal the stored text (D7, D9).
- «Always the same» means the same sections, in the same order, with the same headings and the same fixed sentences
  for empty cases; it does not mean the same numbers.

### D5 — Content: a fixed template, short, plain, without internal codes

```text
# Informe de <proyecto> — <weekday> <d> de <month>, <HH:MM>

<one summary line: objectives done of total · questions presented and unanswered · supervision state in words>

## 1. Objetivos
## 2. Qué se está haciendo
## 3. Cola de la máquina y de la nube
## 4. Lo que espera de ti
## 5. Integración y despliegue
## 6. La supervisión
## 7. <the heading the project declared>        (only when the project declares sections, D13)

Datos tomados a las <HH:MM>. Próximo informe: <weekday> a las <HH:MM>.
```

| Section | Source (read only) | Empty case (fixed sentence) |
|---|---|---|
| 1 | registry `## Meta` and `## Objetivos` table of the lock (`owner['registry']`) | «La supervisora no tiene objetivos anotados.» |
| 2 | registry `## Trabajo en vuelo`; `census.open_sessions` (title, working or idle, last activity) | «Ninguna sesión trabaja ahora en el proyecto.» |
| 3 | `heavy-job status --json` (the project's jobs, queued with place and wait, or holding slots); `cloud-tests status` for the project | «No hay trabajos del proyecto en cola ni en la nube.» / «Esta máquina no tiene cola de trabajos pesados.» when the piece is absent |
| 4 | `ask-queue list --project <checkout> [--subproject] --json`: presented and unanswered, not yet presented, hard limits | «Nada espera de ti ahora.» |
| 5 | `git log -1` of the integration branch the lock's checkout tracks (subject and date only); registry `## Integración y despliegue` last row | «Sin integraciones ni despliegues anotados en este ciclo.» |
| 6 | the lock (phase, heartbeat, state), the watchdog's STALE or DEAD reason, the helper sessions registered, slots of this lock not delivered since the last report and why | — (always has content) |

- **Plain language by construction.** The renderer prints sessions by title, never by id; commits by subject and date,
  never by hash; phases in words (`F1`–`F9` → «trabajando», `guardia` → «de guardia»); no paths, no branch names, no
  command lines.
- **Section 4 never says that something waits for his answer unless it was presented** (`ask-queue` `asked`): presented
  items are «te las he presentado en «<questions session title>» y siguen sin contestar»; the others are «decisiones
  anotadas que aún no se te han presentado» with when they will be (the partial batch window, or the final batch).
- **Short:** at most `max_items` (8) lines per list, then «y N más»; at most `max_chars` (6 000) per report before the
  project section, enforced by the same folding (lists shrink first, never section 1). *Why 6 000:* F4 measured 10 013
  characters with six sections; the limit is about a minute and a half of reading.
- **Objective states in words:** `hecho (verificado: …)` → «hecho y comprobado» (the command is not shown);
  `espera autorización` → «pendiente de una autorización»; `espera a un tercero` → «esperando a otra persona o servicio»;
  `límite duro` → «necesita una decisión tuya que no se puede tomar en tu lugar»; anything else → the registry text
  made readable by the composer (D6).

### D6 — Objectives in sight, and a lint that sends bad text back to its author

- Section 1 is always first, and the summary line counts objectives done of total.
- **The composer makes the registry readable** (`reports.composed_registry`, used by `collect`): every printed cell goes
  through `report_render.readable` — each loose internal code omitted with the brackets, quotes or `:` it leaves empty,
  then a cell longer than `objective_max_chars` (240) cut after its last whole sentence that fits (when that keeps at
  least a third of the limit; else between words, with «…»). A canonical state is kept raw because the renderer prints
  fixed words for it. The work in flight is printed without its ids; a unit that is only an id prints its state, or
  «trabajo anotado sin descripción en palabras». *Why 240:* the median objective bullet in F4 is 563 characters; 240 is
  two lines of the app's chat. Internal codes: an app session id `local_…`, a hexadecimal run of 7 to 40 characters
  with both a letter and a digit, a branch-like `word/word` starting with `feature|fix|hotfix|release`, a path with a
  file extension or starting with `~/` or `/`, a task id like `T3` or `T3.2`.
- `report --lint --session <owner>` judges **the composed report, not the registry**: it reads the same
  `composed_registry` and prints one `REPORTLINT <kind> <where> «<excerpt>»` per finding, exit 1 if any. Kinds left:
  `no-objectives` (table missing or empty) and `internal-code` (a printed objective cell with two or more codes, or with
  fewer than two words once its one code is omitted). Never a finding: `hecho (verificado: <comando>)` (the skill's own
  format, printed as «hecho y comprobado»), a long cell, one loose code, a done objective's criterion, the work in
  flight. With `--slot <slot>` it checks a stored report instead: `shape`, `too-long` (over `max_chars`) and
  `internal-code` in the renderer's own text; the self-test runs it on its fixtures.
- Gate: the supervisor's Stop hook blocks **at most once per supervisor and report turn** (the newest slot that has
  passed, `hook.json` `lint_turn`), naming the cells in words; `report --lint` shows the same on demand. *Changed after
  the independent review (2026-12-05):* the first version linted the registry as written and blocked once per registry
  sha; supervisors rewrite their registry every round, so it blocked almost every turn, and it flagged the command of
  `hecho (verificado: …)`, which the skill requires and the report never prints. *Rejected: send every code back to the
  author* — a control that interrupts turn after turn costs more than the code it removes.

### D7 — Delivery: the app task wakes the reports session with the report itself

- **Waker:** `revive` (run by the app task every 15 min, F7) plans a target with `reason: report` for the newest
  generated, unpublished, not superseded slot of each active lock whose `reports` session has a non-archived record.
  One target per lock and run; `retry_min` (15) between attempts; `max_attempts` (3) per slot, after which the slot is
  `giveup` and D9 takes over. A busy reports session is skipped (`BUSY`). The task only sends a message to a session
  that exists; it never opens one, and this change does not touch its text (D10).
- **Message:** the marker `reports_marker` (default `[informe de supervisión]`), one line of instructions and the report
  between two `---` lines:

  ```text
  [informe de supervisión] <proyecto>, informe de las <HH:MM>. Responde solo con el texto que va entre las dos líneas «---», tal cual, sin añadir ni quitar nada y sin usar herramientas.
  ---
  <the stored report>
  ---
  ```

- **The reports session needs no tools and no memory.** Each wake carries the whole job, so a permission mode that would
  prompt for a command cannot stop it (*rejected: «run `report --show`»*), and clearing or replacing the session never
  loses anything (D11).
- **Proof of delivery is observed, never declared.** The Stop hook recognises the reports session (lock field, mapping
  the CLI session id as `closing.closer_lock_of` does), finds the newest report message in its transcript, and compares
  its final text with the stored slot text after normalising (Unicode NFC, trailing spaces of each line, leading and
  trailing blank lines). Equal: `published_at`, `published_by: reports`. Different: one block («tu mensaje final tiene
  que ser exactamente el informe…»); a second different end is logged and counts as a failed attempt.
- **Only the newest slot is ever sent.** When a newer slot is generated, an older unpublished one becomes `superseded`,
  and section 6 of the newer report names it with its reason («El informe de las 02:00 no se pudo entregar: …»).
- **Cost:** one turn of a cheap model per lock and slot. INFERENCE from F16: a cold wake of a fresh-ish helper is about
  100 000 tokens of cache write, 0.40 units on the default model; three a day for ten locks is about 12 units a day,
  roughly two plan points.
- *Rejected: a background wait in the reports session* (F3, M5). *Rejected: the supervisor sends it* — it may sleep 6 h
  on guard, and each wake of a big supervisor context costs several times a helper's. *Rejected: a machine routine* — it
  has no app tools to message a session. *Rejected: a proposal card* — the skill forbids cards for helper sessions.
- **H2:** if the app shows the incoming message in full, the developer sees the report twice. The reply stays verbatim
  anyway: it is the message the app notifies and Remote Control shows. Shortening it is a later change, after task 0.2.

### D8 — The message gate accepts the report marker only for a planned report

`cross-project-message-gate` gains a second marker in `supervisor_revive`: a message containing `reports_marker` passes
only when `revive.json` has an entry of kind `report` for that destination, planned within `supervisor_revive_valid_s`,
whose `message_sha` equals the sha of the text, once per plan (the same rules as the revive marker). Any other use of the
marker falls through to the normal gate. `human_turns` adds the marker to its automatic-message list (F11 already covers
the cross-session form; this is a second guard).

### D9 — The ladder when the reports session cannot deliver

| Rung | Condition (detector) | Signal | Gate / action |
|---|---|---|---|
| 1 | slot generated, reports session registered | — | D7 |
| 2 | not published `deliver_grace_min` (45) after its instant, and: no reports session, or its record archived or missing, or the slot is `giveup`, or the last open was refused | the supervisor's Stop gate, at the end of any turn it takes anyway; watcher line `REPORTDUE <slot> <reason>` (also on guard) only when the reports session exists and failed (`giveup`, `wrong-text`), or with `wake_supervisor_without_session` on | the supervisor's Stop gate blocks until it runs `report --show <slot> --session <owner>` and its final text contains the stored report as one block; at most 2 blocks per slot; then `published_by: supervisor` |
| 3 | not published `notify_after_min` (120) after its instant | watchdog `REPORTUNSEEN <key> <slot>` | **one** desktop notification per report turn for the whole machine (`report-notice.json`, `notified_at` in each slot): how many projects have a report he has not seen, which, and which of them have no reports session |

- Reasons: `no-session`, `archived`, `declined`, `giveup`, `wrong-text`.
- *Changed after the independent review (2026-12-05):* the first version woke the supervisor with `REPORTDUE` for every
  reason, so a supervision without a reports session was woken three times a day only to paste a report: with ten
  supervisions about thirty wakes of a large context a day, each several times the cost of a helper's wake (D7). Now the
  reasons without a usable session (`no-session`, `archived`, `declined`) never wake a resting supervisor
  (`reports.wake_supervisor_without_session`, `false` by default): the report is composed and kept in the supervision's
  report folder anyway, the supervisor's Stop gate hands it over in the next turn it takes for any other reason, and
  the next slot replaces what is left. The desktop notice was per project and slot (thirty a day); it is one per slot.
- *Why 45 min:* three task runs after the slot. *Why 120:* the supervisor's watcher may back off up to 2 h only when
  nothing happens; `REPORTDUE` is an event, so 120 min leaves at least one wake.
- A notification is not a delivery: the slot stays unpublished and the next report names it.

### D10 — A missing reports session, and what happens outside a developer turn

- **Detector** `reports.lacks_reports(owner)`: option on, lock `running` (any phase, guard included), project not
  paused, no provider-fallback episode, lock started more than `no_reports_grace_min` (10) ago, and no `reports` field or
  its record archived or missing.
- **Signals:** `beat` stderr `SIN SESIÓN DE INFORMES: …` every beat (naming an existing session with the exact title if
  there is one, as `no_mailbox_hint` does); the flag `SIN SESIÓN DE INFORMES` in `list` and `status`; the watchdog line
  `NOREPORTS <key> <title> since <started>`; and, once a slot exists, `REPORTDUE … no-session` (D9).
- **Adoption without any open:** a session carries the reports title when its folded title is the configured one or
  that title as the toolkit's own child rename leaves it (`titles.is_reports_title`, the one recogniser, also used by
  the child rename, which leaves it alone, and by `closing.is_reports_row`). When the lock lacks its session, the
  watchdog, `beat`, the watcher (at most every 10 min, only when it would say `REPORTDUE … no-session`) and the owner's
  developer turn adopt the candidate with the most recent activity (`reports_auto_adopt`, default on), print
  `REPORTS-ADOPTED` and list the others in `REPORTS-OTHERS` without touching them. *Changed after the independent review
  (2026-12-05):* the first version matched the exact title only and adopted none of two, so a session the child rename
  had prefixed was asked for again, reported as missing and kept a second series of reports.
- **Gate in a developer turn:** when the turn being stopped contains a genuine developer input (as `human_turns`
  defines it) newer than the session's previous final message, the supervisor's Stop gate blocks once with the exact
  `start_session` to call (title, model and effort of the Messenger row, no worktree, inherited mode), then
  `beat --reports <id>`, then `detach_session`. The gate passes when the transcript of that turn shows a
  `start_session` call whose result is a refusal or an error: the refusal is recorded (`reports_declined_at`, the app's
  words) without the supervisor having to claim it, and the gate does not ask again for `declined_wait_min` (120) nor
  before the next developer turn.
- **Outside a developer turn** (the supervisor was started or woken by another session, a task or a notice; H1 aside):
  - the supervisor does not call `start_session`, retry it or work around it, and shows no card;
  - **no scheduled task opens the session.** A session started by a schedule asks the developer to approve every
    session-management tool (the app does it even in bypass mode), and the `reanimar-supervisoras` task already lists
    `start_session` among the tools it must never use (`scheduled-task-approval` rule of the validator), so the opener
    stays the supervisor in a developer turn: detector `lacks_reports`, signal `SIN SESIÓN DE INFORMES` and `NOREPORTS`,
    gate the Stop block above (once per developer turn, then `declined_wait_min` after a refusal);
  - reports are still generated every slot (D3), kept in the supervision's report folder and handed over by rung 2 in
    the supervisor's own session the next time it takes a turn (nobody wakes it for that, D9), so the developer still
    gets the report, and one desktop notice per slot for the whole machine tells him which projects wait;
  - the gap is visible: the beat hint, `NOREPORTS`, the flag in `list`, section 6 of each report («La supervisión aún
    no tiene su sesión de informes; los informes salen en la sesión supervisora»);
  - the session is opened in the first turn the developer writes in the supervisor (the gate above), or adopted at once
    if he opens it himself with the exact title.

### D11 — A full reports session

- **Full:** the context of its latest assistant record (prompt tokens, the same reading `session-recycling` uses) is at
  least `full_tokens` (130 000) and at least `full_growth_tokens` (40 000) over what the session held at the end of its
  first turn (`ctxread.first_turn_state`, the reading the recycle floor uses); it is not full while that turn runs, and
  `full_tokens` alone decides when the turn cannot be read. *Why the margin:* a machine with many instructions and tools
  can start a session over 130 000 (seen: about 131 000 on the first call, 145 000 at the end of the first turn), so
  every new reports session was born full and rotating it changed nothing; 40 000 is about nine slots, three days.
  *Why `full_tokens`:* `session-recycling` makes a helper due when the saving reaches 30 000 tokens over a fresh
  base of about 93 000 (90 000 + 3 000 pick-up), i.e. around 123 000; 130 000 keeps both rules close. INFERENCE: one
  slot adds about 4 000–5 000 tokens (the message and the reply), so a session fills in about three days.
- **`session-recycling` does not cover it:** its roles are `supervisor`, `questions`, `closer` and `child`, with no
  `reports`, and its config drops a role list that holds an unknown role. Adding the role would be new functionality
  with no spec, so it is not added: the reports session always rotates as below, whether recycling is on or off.
- **The rotation:** `report --status` prints `FULL <key> <id> ctx=<n>`, `beat` prints
  `REPORTFULL`, and in a developer turn the supervisor's Stop gate (once per turn) asks for a rotation: open a new
  session with the same title, `beat --reports <new>` (the old id moves to `reports_previous`), the old one is renamed
  with `reports_previous_suffix` (« (anterior)») by `titles`, and archived only under the same authorisation as any
  finished session (F4b); without it, one `ask-queue` item per lock (`--key reports-previous:<key>`, default «Dejarla
  sin archivar», blocks «nada»). Outside a developer turn nothing is forced: the app's own compaction bounds the
  session, and its state is all on disk.
- *Rejected: the supervisor clears it with `clear_session`.* That is recycling under another name, and the app refuses
  a supervisor clearing a session it did not start (task 0.3).

### D12 — Pause, fallback, standby, no usage, a silent supervisor

| Situation | Generation | Delivery | Signals and gates |
|---|---|---|---|
| Project paused (`project-pause status`) | none | none | none: no hint, no `NOREPORTS`, no `REPORTDUE`, no gate |
| Provider-fallback episode | yes (no model turn) | held (F10) | `REPORTDUE` held; after the episode only the newest slot is sent |
| Standby machine | none | held | none |
| Account without usage | yes | held (F10) | rung 3 still notifies |
| Supervisor STALE or DEAD | yes (watchdog) | rung 1 unchanged | section 6 says it; rung 2 cannot help, rung 3 notifies |
| Lock released | none for that lock | none | none |

Slots skipped while paused or on standby are neither generated nor named later. After `project-pause resume`, the next
slot is generated as usual. A slot not generated in time for another reason is `MISSED` in `report --status` only: the
next report does not name it (the developer never saw the slot, so a line about it would be a puzzle, not information).
Slots that were generated but could not be delivered are still named («no se pudo entregar»).

### D13 — Sections a project adds

- Project override key `reports_sections` in piece `supervision`, class *declare*: `{"heading": "<text>", "argv":
  ["<program>", "<arg>", …]}`.
- Run by `collect` without a shell, cwd the main checkout, timeout `section_timeout_s` (60), environment reduced to
  `PATH`, `HOME`, `LANG`, `TZ` plus `SUPERVISOR_REPORT_NOW` (the slot instant, ISO 8601) and `SUPERVISOR_REPORT_SLOT`.
  Its stdout (UTF-8, at most `section_max_chars`, 4 000) goes into the snapshot and is printed as section 7 under the
  declared heading.
- **Guard rails** (the key is honoured as soon as written, because a project only describes itself): every relative
  element of `argv` must resolve inside the repository; at least one element must be a file tracked by git at the main
  checkout's HEAD (an untracked file planted in a clone never runs); an absolute `argv[0]` must be an interpreter on
  `PATH` (`python3`, `bash`, `sh`, `node`, `php`). A key that breaks a rail counts as absent, with one `REPORTCMD
  invalid` line.
- Failure (exit code, timeout, too long, not UTF-8): section 7 says «La sección propia del proyecto no se pudo generar.»
  and `beat` prints `REPORTCMD <reason>`; the rest of the report is unaffected.
- The project's command is responsible for its own determinism (same state and same `SUPERVISOR_REPORT_NOW`, same
  output); the toolkit only guarantees that what it captured is what is printed (D4).
- *Kept as declare (the brief's class):* the project already runs its own code in every supervised session; the rails
  above stop a file nobody committed from running. *Rejected: grant.* It would need the owner's approval for a section
  of text.

### D14 — Configuration, commands and exit codes

Object `reports` in `global/config/supervision.json` and `settings.DEFAULTS`; a wrong type keeps that key's default, a
wrong `enabled` is off.

```json
"reports": {
  "enabled": true,
  "slots": ["02:00", "10:00", "18:00"],
  "timezone": "",
  "session_title": "Informes de la supervisión de {project}",
  "session_titles": ["informes de la supervisión"],
  "previous_suffix": " (anterior)",
  "marker": "[informe de supervisión]",
  "poll_s": 60,
  "generate_grace_min": 15,
  "deliver_grace_min": 45,
  "notify_after_min": 120,
  "retry_min": 15,
  "max_attempts": 3,
  "no_reports_grace_min": 10,
  "declined_wait_min": 120,
  "auto_adopt": true,
  "full_tokens": 130000,
  "full_growth_tokens": 40000,
  "max_chars": 6000,
  "max_items": 8,
  "objective_max_chars": 240,
  "section_timeout_s": 60,
  "section_max_chars": 4000,
  "keep_days": 14
}
```

*Why three slots 8 h apart:* any stretch of work is at most 8 h away from a report, and three wakes a day bound the
cost (D7). The hours are a neutral default; the machine's override sets its own. Slots that are not `HH:MM`, repeated,
or empty give the default list.

| Command | Output | Exit |
|---|---|---|
| `report [--session S] [--now ISO]` | the report for now (not stored) | 0 · 7 off or paused |
| `report --ensure [--session S\|--all] [--now ISO]` | `GENERATED <key> <slot>` per new file | 0 |
| `report --status [--session S\|--all] [--json]` | per lock: `OK <key> <slot> by=<reports\|supervisor>`, `DUE <key> <slot> attempts=<n> reason=<r>`, `MISSED <key> <slot>`, `NOREPORTS <key>`, `FULL <key> <id> ctx=<n>`, `PAUSED <key>`; `OFF` | 0 nothing late · 1 a slot past `deliver_grace_min`, `MISSED` or `NOREPORTS` |
| `report --show <slot> --session S` | the stored text; records `shown_at` | 0 · 3 unknown slot |
| `report --verify <slot> --session S` | `VERIFY-OK` or `VERIFY-DIFF <first differing line>` | 0 · 1 |
| `report --lint --session S` | `REPORTLINT-OK` or `REPORTLINT …` lines | 0 · 1 |
| `beat --reports <id>` / `beat --reports-declined "<why>"` | as `beat` | as `beat` |

### D15 — Migration of a project that has its own report (described, not executed)

1. Its script gains a «sections» mode that prints only what is specific to the project (for project A: what was sent,
   what blocks its own queue, replies received). Objectives, questions for the developer, the machine queue and the
   supervision's state are left to the toolkit.
2. Its hand-written objectives file moves into the registry's `## Objetivos` table, one row per objective, each within
   `objective_max_chars`; `report --lint` is clean before the switch.
3. The project declares `reports_sections` in `.claude/toolkit-override/supervision.json` (committed, so the tracked-file
   rail passes).
4. For one day both run; a coverage check lists every heading and every line kind of the old report and where it
   appears in the new one (toolkit section or project section). Nothing is dropped without a written reason in the
   project's decision log.
5. Its reports session is adopted (`beat --reports <id>`, or the watchdog's auto-adoption once its title matches); it
   stops its own background wait (`kill` of its own PID); its old rule says it is superseded; the old slot files stay
   where they are as history.

### D16 — Skill text

- New `reference/informes.md`: what the reports session is, its brief (for a human reader: the session itself needs
  none, D7), the ladder, the gates, what happens outside a developer turn, rotation, migration.
- `vigilancia.md`: rows `REPORTDUE`, `REPORTLINT`, `REPORTFULL`, `REPORTCMD`, `SIN SESIÓN DE INFORMES`; the helper list
  in §W mentions it is hidden without `--exclude`.
- `arranque.md`: the opening turn opens three helpers (questions, closing, reports).
- `cambios.md`: one entry with the once-only steps (adopt or open; run `report --lint`; fill the objectives table).
- The core `SKILL.md` may change words in «Abrir sesiones y permisos» to name the third helper, but its character count
  must not grow (F17; checked by task 10.4).

### Implementation notes (2026-12-05, from building sections 6 to 10)

- **`REPORTCMD` carries its slot.** The line is `REPORTCMD <reason> <key> <slot>`; the reason is also stored in the
  slot's state (`section_reason`) so every `beat` repeats it until the next slot, whichever process generated the slot
  (the watcher and the watchdog generate silently).
- **The watcher holds a paused project.** `wait` sleeps while a pause lasts and prints `RESUMED` when it ends, so
  «no `REPORTDUE` for a paused project» is proved by the watcher still sleeping; `due_slots` also returns nothing.
- **`FULL` is a second line, not a replacement.** `report --status` prints it after the lock's `OK` or `DUE` line and
  it never makes the exit code 1 (a full session still delivers).
- **No recycling link.** `session-recycling` has no `reports` role, so `full_session` does not look at recycling at
  all: rotation is the only path (the former `recycling_covers` branch could never be true and was removed).
- **Watchdog adoption wins over a test fixture.** A live, non-archived session with the exact title is adopted by the
  watchdog on its own pass (task 5.4), so tests that need «no session» archive the fixture first.

## Risks / Trade-offs

- **Cost.** About two plan points a day for ten locks with a reports session (D7). Without one, nothing is woken: the
  thirty daily wakes of a supervisor's large context the first version caused are gone (D9). Mitigation: the cheapest
  row, tool-free turns, D11.
- **The developer reads the report twice** if H2 holds (D7).
- **A supervisor that never gets a developer turn** never opens the session; rung 2 keeps him informed in the
  supervisor's window the next time it works, one desktop notice per slot tells him which projects have a report
  waiting, and the gap is visible in every report. Nothing wakes the supervisor for it (D9).
- **Clock and time zone.** Slots use `zoneinfo`; a daylight-saving change can make a slot instant not exist or repeat.
  A missing local time maps to the next existing minute; a repeated one is the first occurrence. Tested in task 2.3.
- **A project's section command** is code from the repository; D13's rails limit what runs.
- **Interaction with `task-watchdog`** (another change in flight): no shared signal names; both add Stop-gate links, so
  the implementer of the second one to merge places its links after the other's and runs both test classes.

## Notes for the override maintainer

The machine's private override may set: `reports.slots`, `reports.timezone` and `reports.enabled` (to switch it off).
No private value is needed for the feature to work.
