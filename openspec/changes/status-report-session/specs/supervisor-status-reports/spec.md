# Spec Delta — supervisor-status-reports

## Purpose

Every live supervision of an active project has a reports session that shows the developer, three times a day by
default, a short report in plain language with the objectives first, produced by code from the real state and never
rewritten. Each requirement names its control in four lines: the **Detector** (code reading real state), the **Signal**
(a watcher line, a `beat` hint, a status line or a notice), the **Gate** (a Stop-hook block or a refusal) and the
**Test** that makes it fail. Design decisions are `design.md` D1–D16. «Active project» means a project that
`project-pause status` does not list. «Developer turn» means a turn whose transcript holds a genuine developer input (as
`human_turns` defines it) newer than the session's previous final message.

## ADDED Requirements

### Requirement: Every live supervision of an active project has a registered reports session

With `reports.enabled` on, every supervision lock in state `running` (any phase, guard included) of an active project,
started more than `no_reports_grace_min` minutes ago, SHALL have a lock field `reports` naming an app session whose
record exists and is not archived. `supervisor-lock beat --session <owner> --reports <local_id>` SHALL set it.

**Detector**: `reports.lacks_reports(owner)`.
**Signal**: `beat` prints `SIN SESIÓN DE INFORMES: …` on stderr on every beat; `list` and `status` add the flag `SIN SESIÓN DE INFORMES`; the watchdog prints `NOREPORTS <key> <title> since <started>`.
**Gate**: the developer-turn block of the next requirement, and the supervisor's delivery block (rung 2 of the ladder).
**Test**: unit tests on synthetic locks and app records through `beat`, `list` and `watchdog`.

#### Scenario: A young lock is not flagged
- **GIVEN** a running lock started 5 minutes ago with no `reports` field
- **WHEN** `beat --session <owner>` runs
- **THEN** stderr has no `SIN SESIÓN DE INFORMES` line

#### Scenario: An older lock without a reports session is flagged everywhere
- **GIVEN** a running lock of an active project started 30 minutes ago with no `reports` field
- **WHEN** `beat`, `list` and `watchdog` run
- **THEN** `beat` stderr has a line starting with `SIN SESIÓN DE INFORMES:`, the lock's `list` line ends with the flag,
  and the watchdog prints `NOREPORTS <key> <title> since <started>`

#### Scenario: A registered but archived reports session counts as missing
- **GIVEN** a lock whose `reports` names an app record with `isArchived: true`
- **WHEN** `beat` runs
- **THEN** the `SIN SESIÓN DE INFORMES` line is printed

#### Scenario: A guard lock is still a live supervision
- **GIVEN** a lock in phase `guardia`, older than the grace, with no `reports`
- **WHEN** `beat` runs
- **THEN** the `SIN SESIÓN DE INFORMES` line is printed

#### Scenario: Option off, or project paused
- **GIVEN** an older lock with no `reports`, and either `reports.enabled` false or its project paused
- **WHEN** `beat`, `list` and `watchdog` run
- **THEN** none of them prints the flag, the hint or `NOREPORTS`

#### Scenario: Registering
- **WHEN** `beat --session <owner> --reports local_r` runs on the owner's lock
- **THEN** the lock's `reports` is `local_r` and the next `beat` prints no `SIN SESIÓN DE INFORMES` line

### Requirement: A missing reports session is opened in the first developer turn

When the supervisor ends a developer turn and `lacks_reports(owner)` holds, its Stop hook SHALL block once with the exact
`start_session` call to make (the configured title, the Messenger row's model and effort, no worktree), followed by
`beat --reports <id>` and `detach_session`. In a turn without a developer input it SHALL NOT block for a missing
reports session.

**Detector**: `lacks_reports` plus the turn's origin read from the transcript.
**Signal**: the block text; later, `REPORTDUE … no-session` if the slot is still undelivered.
**Gate**: this Stop block, one per turn (`stop_hook_active`).
**Test**: hook payloads with synthetic transcripts and locks.

#### Scenario: Developer turn without a reports session
- **GIVEN** a lock that lacks its reports session and a transcript whose last turn starts with a developer message
- **WHEN** the owner's Stop hook runs with `stop_hook_active` false and the watcher armed
- **THEN** it returns a block whose reason contains the configured title, `start_session`,
  `beat --session <owner> --reports` and `detach_session`

#### Scenario: Automatic turn
- **GIVEN** the same lock and a last turn opened by a message from another session or a task
- **WHEN** the owner's Stop hook runs
- **THEN** it does not block for the reports session

#### Scenario: One block per turn
- **GIVEN** the block was returned in this turn
- **WHEN** the Stop hook runs again with `stop_hook_active` true
- **THEN** it returns no block for the reports session

### Requirement: A refused open is recorded from the app's answer and not retried at once

When the turn's transcript shows a `start_session` call whose result is a refusal or an error, the owner's Stop hook
SHALL NOT block for the reports session, SHALL record `reports_declined_at` and the app's words in the lock, and SHALL
NOT block for that reason again for `declined_wait_min` minutes nor before the next developer turn. A refusal claimed
without such a call SHALL NOT count.

**Detector**: the `start_session` tool call and its result in the transcript.
**Signal**: `REPORTDUE <slot> declined` for undelivered slots meanwhile.
**Gate**: the open block of the previous requirement, resumed after the wait.
**Test**: hook payloads with synthetic transcripts.

#### Scenario: The app refused the open
- **GIVEN** a developer turn whose transcript has a `start_session` tool call with an error result
- **WHEN** the owner's Stop hook runs
- **THEN** it does not block for the reports session, and the lock has `reports_declined_at` and the error text

#### Scenario: A claimed refusal without a call does not count
- **GIVEN** a developer turn with no `start_session` call, in which `beat --reports-declined "no se pudo"` ran
- **WHEN** the owner's Stop hook runs
- **THEN** it still blocks once for the reports session

#### Scenario: The wait ends on the next developer turn after the delay
- **GIVEN** `reports_declined_at` 30 minutes ago and `declined_wait_min` 120
- **WHEN** a developer turn ends now, and another developer turn ends 3 hours later
- **THEN** the first returns no block for the reports session and the second blocks once

### Requirement: An existing session with the reports title is adopted without opening one

With `reports.auto_adopt` on and a lock lacking its reports session, the first of the watchdog, `beat`, the watcher and the
owner's developer turn to see a non-archived session in its scope that carries the reports title SHALL register the one
most recently active as `reports`, list the others and leave them untouched. One function, `titles.is_reports_title`
(the configured title, or the one the child rename leaves, folded), serves adoption, the rename and the census.

**Detector**: the app records scanned with `titles.is_reports_title` within the lock's scope.
**Signal**: `REPORTS-ADOPTED <key> <id> «<title>»` and, with others, `REPORTS-OTHERS <key> <ids>`.
**Gate**: none (registration is automatic); the developer-turn open block runs only when nothing was adoptable.
**Test**: synthetic app records through `watchdog`, `beat`, `wait`, `titles` and the owner's Stop hook.

#### Scenario: One candidate
- **GIVEN** a lock without `reports` and one app record in its checkout titled exactly as configured
- **WHEN** the watchdog runs
- **THEN** the lock's `reports` is that record's id and the watchdog log has one adoption line

#### Scenario: The title the child rename gave it
- **GIVEN** a lock without `reports` and an app record titled «<project> · Informes de la supervisión de <project>»
- **WHEN** the watchdog, `beat`, the watcher or a developer turn of the owner runs first
- **THEN** that one adopts it, and none of `NOREPORTS`, `REPORTDUE … no-session`, the `SIN SESIÓN DE INFORMES` hint or
  the open block appears; `titles` proposes no child rename for it

#### Scenario: Two candidates
- **GIVEN** two such records, the second more recently active
- **WHEN** the watchdog runs
- **THEN** the lock's `reports` is the second, the log lists the first in `REPORTS-OTHERS`, and the first is not
  renamed, closed or archived

#### Scenario: A similar title of a working session is not a candidate
- **GIVEN** app records titled «Sesión de informes de conducta», «Informes de la supervisión de <project> y más cosas»
  and «<project> · Informes de la supervisión de <other project>» in the same checkout
- **WHEN** the watchdog runs
- **THEN** none is adopted and they stay normal sessions for the census

### Requirement: The reports session is a helper, not project work

The registered reports session (and any `reports_previous`) SHALL be excluded, without any `--exclude` flag, from the
census rows of `open`, from `closable`, from the backlog's working-session count, and from the watcher's `TURN`,
`STATUS`, `ALLIDLE`, `NOWAKE`, `IDLE`, `HUNG`, `HANDOFF` and `CLOSABLE` lines; `release` SHALL NOT count it as open.
`titles` SHALL know the role `reports`, and `rc` SHALL list it when `remote_control_always` is on.

**Detector**: `closing.is_helper_row` and the census `mine` set include the lock's `reports` and `reports_previous`.
**Signal**: `RENAME` and `DETACH` lines for the role `reports`.
**Gate**: the existing titles and Remote Control Stop links.
**Test**: `wait` with `SUPERVISOR_WAIT_READY` and synthetic records; `open`, `closable`, `release`, `titles`, `rc`.

#### Scenario: Its turn does not wake the supervisor
- **GIVEN** a watcher `wait --owner <owner>` with no `--exclude` and the reports session going busy then idle
- **WHEN** the watcher polls
- **THEN** it prints no `TURN` or `STATUS` line for it

#### Scenario: It is never closable and does not block release
- **GIVEN** the reports session idle for 3 hours
- **WHEN** `closable` and `release` run
- **THEN** `closable` prints no `CLOSABLE` line for it and `release` does not count it as open

#### Scenario: Title and lineage
- **GIVEN** the reports session titled otherwise, and hanging from the supervisor
- **WHEN** `titles --session <owner>` runs
- **THEN** it prints `RENAME <id> reports «…» -> «<configured title>»` and `DETACH <id> reports (cuelga de <owner>)`

### Requirement: Slots are generated once, by the machine, at configurable times

`supervisor-lock report --ensure` SHALL write, for each covered lock that is due, the snapshot and the rendered report of
the newest due slot, once: a slot is due from its instant until the next slot's instant, an existing slot file SHALL
never be rewritten, and concurrent calls SHALL produce one file. Slots SHALL come from `reports.slots` in the zone
`reports.timezone` (empty: the machine's zone); an invalid list SHALL give `["02:00", "10:00", "18:00"]`.

**Detector**: `reports.due_slot(lock, now)` and the slot files on disk.
**Signal**: one `GENERATED <key> <slot>` line per written slot.
**Gate**: a flock per lock folder; the write is skipped when the file exists.
**Test**: a fake clock (`--now`), a temp home, two concurrent processes.

#### Scenario: First call after the slot instant
- **GIVEN** slots `02:00, 10:00, 18:00` and no file for today 10:00
- **WHEN** `report --ensure --session <owner> --now <today 10:03 local>` runs
- **THEN** it prints `GENERATED <key> <today>T10:00` and writes `<today>T1000.md` and `<today>T1000.json`

#### Scenario: Idempotent
- **WHEN** the same command runs again at 10:07
- **THEN** it prints nothing and the file's bytes and mtime are unchanged

#### Scenario: Two generators at once
- **WHEN** two processes run `report --ensure --all` at the same instant
- **THEN** exactly one `GENERATED` line exists in total and one file per slot

#### Scenario: Invalid slot list
- **GIVEN** `reports.slots` is `["25:00", "10:00", "10:00"]`
- **WHEN** the settings load
- **THEN** the slots are the default three

#### Scenario: Daylight-saving gap
- **GIVEN** a slot `02:30` on the night the local clock jumps from 02:00 to 03:00
- **WHEN** `due_slot` computes that night's instant
- **THEN** the instant is 03:00 local, and it is generated once

### Requirement: Three independent generators keep slots from being missed

The watchdog SHALL call `report --ensure --all` on every run, the supervisor's watcher SHALL call it for its lock every
`reports.poll_s` seconds, and `beat` SHALL call it for its lock; their errors SHALL go to `report-errors.log` without
changing their own output or exit code. A slot not generated within `generate_grace_min` of its instant SHALL be
`MISSED` in `report --status`; the next report SHALL NOT announce it.

**Detector**: slot instant plus `generate_grace_min` against the files on disk.
**Signal**: `MISSED <key> <slot>` in `report --status`.
**Gate**: `report --status` exits 1 (the self-test's healthy probe fails on it).
**Test**: each caller with a fake clock; a collector that raises.

#### Scenario: The watchdog alone generates
- **GIVEN** no supervisor watcher and no beat after 10:00
- **WHEN** the watchdog runs at 10:05 and at 10:10
- **THEN** the 10:00 slot is written once

#### Scenario: A failing collector does not break the caller
- **GIVEN** a collector that raises
- **WHEN** `beat` and the watchdog run
- **THEN** their output and exit codes are those of a run without reports, and `report-errors.log` has the error

#### Scenario: Missed slot
- **GIVEN** no generator ran between 10:00 and 10:20
- **WHEN** `report --status --session <owner> --now <10:20>` runs
- **THEN** it prints `MISSED <key> <today>T10:00` and exits 1, and the 18:00 report does not name the 10:00 slot

### Requirement: The report is deterministic and nobody rewrites it

`render(snapshot)` SHALL be a pure function of the stored snapshot: no clock, environment, locale or file access. The same
snapshot SHALL always render the same bytes, and `report --verify <slot>` SHALL exit 0 when re-rendering the stored
snapshot reproduces the stored `.md` byte for byte and 1 otherwise. Nothing in the toolkit SHALL modify a stored slot
file after it is written.

**Detector**: `report --verify`.
**Signal**: `VERIFY-DIFF <line>`.
**Gate**: both delivery comparisons (reports session and supervisor) accept only the stored file's text.
**Test**: render twice under different `TZ`, `LANG` and clock; mutate a stored file and run `--verify`.

#### Scenario: Same snapshot, same bytes, whatever the environment
- **GIVEN** a stored snapshot
- **WHEN** it is rendered twice, once with `TZ=UTC LANG=C` and once with another zone and locale, at different times
- **THEN** both outputs are byte-identical to the stored `.md`

#### Scenario: A changed file is caught
- **GIVEN** a stored `.md` edited by hand
- **WHEN** `report --verify <slot> --session <owner>` runs
- **THEN** it prints `VERIFY-DIFF` with the first differing line number and exits 1

### Requirement: The report always has the same sections in the same order

Every report SHALL have, in the order of `design.md` D5: a title line, one summary line, six numbered sections
(objectives; work in flight; machine and cloud queue; what waits for the developer; integration and deploy; the
supervision), a seventh only when the project declares sections, and a closing line. An empty section or a missing
source SHALL print its fixed sentence.

**Detector**: the renderer's template.
**Signal**: `REPORTLINT shape report …` from `report --lint --slot <slot>` if a heading is missing or out of order.
**Gate**: the self-test fails on a shape finding.
**Test**: fixture snapshots, empty and full, through `render`.

#### Scenario: Exact headings and framing lines
- **GIVEN** a full fixture snapshot of project «Demo» for the 10:00 slot of Monday 30 November 2026, with the next slot
  at 18:00
- **WHEN** it is rendered
- **THEN** the first line is `# Informe de Demo — lunes 30 de noviembre, 10:00`, the headings are exactly
  `## 1. Objetivos`, `## 2. Qué se está haciendo`, `## 3. Cola de la máquina y de la nube`, `## 4. Lo que espera de ti`,
  `## 5. Integración y despliegue` and `## 6. La supervisión` in that order, and the last line starts with
  `Datos tomados a las` and contains `Próximo informe: lunes a las 18:00`

#### Scenario: Fixed headings even with nothing to say
- **GIVEN** a snapshot with no objectives, no sessions, no jobs, no questions and no integrations
- **WHEN** it is rendered
- **THEN** all six headings appear in order, each with its fixed sentence, and there is no `## 7.` heading

#### Scenario: Missing optional pieces
- **GIVEN** a machine without `heavy-job` and without `cloud-tests`
- **WHEN** section 3 is rendered
- **THEN** it prints the fixed sentence for an absent queue and no error

### Requirement: The report speaks in plain words, without internal codes

Text produced by the renderer SHALL contain no app session id, no commit hash, no branch name, no path and no command
line: sessions SHALL be named by title, commits by subject and date, phases and states in words.

**Detector**: the shared internal-code patterns of `design.md` D6, applied to the rendered text.
**Signal**: `REPORTLINT internal-code report «<excerpt>»`.
**Gate**: the self-test fails on any finding in a rendered fixture.
**Test**: fixture snapshots with ids, hashes, branches and paths in every source.

#### Scenario: Ids never reach the text
- **GIVEN** sources whose sessions have ids `local_…`, whose last commit has a hash, and whose work in flight names a
  branch `feature/x`
- **WHEN** the report is rendered
- **THEN** it contains no `local_`, no 7-to-40-character hexadecimal run with a letter and a digit, and no `feature/`

### Requirement: The report is short enough to read at a glance

Each list SHALL show at most `max_items` lines and then «y N más», and the report before section 7 SHALL be at most
`max_chars` characters, folding lists before ever shortening section 1.

**Detector**: the renderer's length accounting.
**Signal**: `REPORTLINT too-long report` from `report --lint --slot <slot>` if a stored report exceeds the cap.
**Gate**: the self-test fails on it.
**Test**: fixture snapshots with long lists and long text.

#### Scenario: Long lists fold
- **GIVEN** 20 open sessions and `max_items` 8
- **WHEN** section 2 is rendered
- **THEN** it lists 8 sessions and the line «y 12 más»

#### Scenario: Size cap keeps the objectives
- **GIVEN** a snapshot whose full render would be 9 000 characters
- **WHEN** it is rendered with `max_chars` 6 000
- **THEN** the report before section 7 is at most 6 000 characters and section 1 is complete

### Requirement: The report says something waits for the developer only if it was put to him

Section 4 SHALL say that a question waits for the developer only for items that `ask-queue` marks as presented; items
not presented SHALL be counted as noted decisions, with when they will be presented.

**Detector**: the `presented` field of each `ask-queue` item in the snapshot.
**Signal**: the two separate sentences of section 4.
**Gate**: the render path has no sentence that says «espera tu respuesta» for an unpresented item.
**Test**: a fixture with presented and unpresented items.

#### Scenario: Questions not presented are not said to wait for him
- **GIVEN** one presented, unanswered question and two never presented
- **WHEN** section 4 is rendered
- **THEN** it says one question was presented in the questions session and is unanswered, and that two decisions are
  noted and not yet presented, with when they will be

### Requirement: The objectives come first and in words

Section 1 SHALL print the registry's goal and every row of its `## Objetivos` table with its state in words, each cell
made readable by the composer (a loose internal code omitted, a cell over `objective_max_chars` cut at a sentence), and a
summary line counting objectives done of total.

**Detector**: the registry parser of `collect`.
**Signal**: the summary line («N de M objetivos hechos»).
**Gate**: an empty or missing table is a lint finding (next requirement).
**Test**: synthetic registries through `render`.

#### Scenario: States in words
- **GIVEN** objectives in states `hecho (verificado: make test)`, `espera autorización`, `espera a un tercero` and
  `límite duro`
- **WHEN** section 1 is rendered
- **THEN** they read «hecho y comprobado», «pendiente de una autorización», «esperando a otra persona o servicio» and
  «necesita una decisión tuya que no se puede tomar en tu lugar», `make test` does not appear, and the summary line says
  1 of 4 done

#### Scenario: A long cell is cut with sense
- **GIVEN** an objective cell of 400 characters made of sentences and `objective_max_chars` 240
- **WHEN** the report is composed
- **THEN** that cell is at most 240 characters and ends at the end of a sentence, never inside a word

#### Scenario: A loose code is omitted
- **GIVEN** an objective «Publicar la versión nueva (rama feature/v2)» and a goal ending «(fuente: docs/meta.md)»
- **WHEN** the report is composed
- **THEN** it prints «Publicar la versión nueva (rama)» and «(fuente)», and `report --lint` has no finding for them

### Requirement: Unreadable objective text goes back to the supervisor

`report --lint --session <owner>` SHALL judge the report as it will be composed, never the registry as written, and
print one `REPORTLINT <kind> <where> «<excerpt>»` line per finding (`no-objectives`, `internal-code`), exiting 1
when there is any. What the composer already
makes readable, and any format the skill requires in the registry, is never a finding.

**Detector**: `report --lint`, over `reports.composed_registry`, the same function `collect` uses.
**Signal**: the `REPORTLINT` lines, on demand.
**Gate**: the owner's Stop hook blocks at most once per supervisor and report turn (the newest slot that has passed),
however often the registry changes, naming each cell to rewrite in plain words.
**Test**: synthetic registries through `report --lint` and the hook; a realistic registry gives no finding.

#### Scenario: No objectives table
- **GIVEN** a registry without `## Objetivos`
- **WHEN** the report is rendered and `report --lint` runs
- **THEN** section 1 says «La supervisora no tiene objetivos anotados.» and lint prints `REPORTLINT no-objectives` and
  exits 1

#### Scenario: Two codes in a cell
- **GIVEN** an objective cell «Terminar T3.2 en local_ab12cd34»
- **WHEN** `report --lint` runs
- **THEN** it prints one `internal-code` finding for that objective and exits 1

#### Scenario: A realistic registry has no finding for what is not printed
- **GIVEN** objectives `hecho (verificado: python3 -m unittest tests/test_pagos.py)` and `hecho (verificado: make
  smoke)`, a goal that names its source file, a long objective, and a work-in-flight table whose units are session ids,
  hashes and branches
- **WHEN** `report --lint` runs and the owner's turn ends
- **THEN** it prints `REPORTLINT-OK`, exits 0 and the hook does not block

#### Scenario: The gate asks at most once per report turn
- **GIVEN** lint findings that remain
- **WHEN** the owner's turn ends 20 times in a row and the registry changes before each one
- **THEN** the hook blocks once in that report turn, naming the cells, and may block again only in the next one

### Requirement: The reports session is woken from outside with the report itself

`supervisor-lock revive` SHALL plan, for each active lock with a registered, non-archived, idle reports session, one
target with `reason: report` for the newest generated slot that is neither published nor superseded. The target's
`message` SHALL start with `reports.marker`, carry one instruction line and the stored report between two `---` lines,
and its sha SHALL be stored in `revive.json`. Nothing SHALL run in the background of the reports session.

**Detector**: the slot states in `state.json` and the reports session's record.
**Signal**: the `REPORT <session> <key> <slot> attempt=<n>/<max>` line of `revive` and its JSON target.
**Gate**: the message gate (marker accepted only for the planned text) and the delivery comparison.
**Test**: `revive --json` with a temp home and synthetic locks, records and slot files.

#### Scenario: A due slot is planned
- **GIVEN** a slot generated at 10:02, unpublished, the reports session idle
- **WHEN** `revive --json` runs at 10:05
- **THEN** `targets` has one item with `reason` `report`, the reports session id, the slot and a `message` that starts
  with the marker and contains the stored report between `---` lines

#### Scenario: Busy session
- **GIVEN** the reports session is busy
- **WHEN** `revive` runs
- **THEN** it prints `BUSY` for it and plans no report

### Requirement: Wakes are spaced, bounded and only for the newest slot

An attempt SHALL be counted only for a planned wake that `revive` hands to its sender: one it defers in the same pass
(approval, cap per pass, account-switch quota, wake budget, memory) SHALL leave the slot's attempts, last attempt and
status as they were. A slot SHALL NOT be planned again before `retry_min` minutes since its last attempt; after
`max_attempts` attempts `revive` SHALL mark it `giveup` and print `GIVEUP-REPORT <key> <slot>`. When a newer slot is generated, older unpublished
slots SHALL become `superseded`, and the newer report's section 6 SHALL name them and why.

**Detector**: the attempt counter and timestamps in `state.json`.
**Signal**: `GIVEUP-REPORT`; the section 6 sentence.
**Gate**: `revive` plans nothing for a slot inside its spacing, given up or superseded.
**Test**: `revive` at several fake times.

#### Scenario: Retry spacing and give-up
- **GIVEN** the target was planned at 10:05 and not published
- **WHEN** `revive` runs at 10:12, then at 10:20, 10:35 and 10:50
- **THEN** 10:12 plans nothing for it, 10:20 and 10:35 plan attempts 2 and 3, and 10:50 prints `GIVEUP-REPORT` and marks
  the slot `giveup`

#### Scenario: A deferred wake spends nothing
- **GIVEN** a slot whose wake every pass defers for approval
- **WHEN** `revive` runs four times, `retry_min` apart, and then with the approval given
- **THEN** the slot stays `generated` with no attempt, and the last pass plans attempt 1

#### Scenario: Only the newest slot
- **GIVEN** the 02:00 slot unpublished and the 10:00 slot just generated
- **WHEN** `revive` runs
- **THEN** it plans only 10:00, the 02:00 slot is `superseded`, and the 10:00 report's section 6 names the 02:00 report
  as not delivered and why

### Requirement: Delivery is proven by comparing the answer with the stored report

When the reports session ends a turn whose newest incoming message carries the report marker for a slot, the Stop hook
SHALL compare its final text with the stored slot text after normalising (Unicode NFC, trailing spaces of each line,
outer blank lines). Equal: it SHALL record `published_at` and `published_by: reports`. Different: it SHALL block once
asking for exactly the report, then count a failed attempt. The session's own word SHALL never mark a slot published.

**Detector**: the transcript's final text compared with the stored file.
**Signal**: `report --status` prints `OK … by=reports` or `DUE … reason=wrong-text`.
**Gate**: this Stop block.
**Test**: hook payloads with synthetic transcripts of the reports session.

#### Scenario: Verbatim answer
- **GIVEN** a transcript whose last incoming message is the planned report message and whose final text equals the
  report with one extra trailing space on a line
- **WHEN** the reports session's Stop hook runs
- **THEN** it does not block and `state.json` has `published_by` `reports` for that slot

#### Scenario: A summary is refused once
- **GIVEN** a final text that summarises the report
- **WHEN** the Stop hook runs, then again with `stop_hook_active` true and the same text
- **THEN** the first returns a block asking for exactly the report, the second returns nothing, and the slot is still
  unpublished with one failed attempt counted

#### Scenario: A turn the developer opened is not judged
- **GIVEN** the developer writes in the reports session and its final text is an answer to him
- **WHEN** the Stop hook runs
- **THEN** it does not block and records nothing

### Requirement: The message gate lets the report marker through only for the planned text

`cross-project-message-gate` SHALL allow a message containing `reports.marker` only when `revive.json` has an entry of
kind `report` for that destination, planned within `supervisor_revive_valid_s`, whose `message_sha` equals the text's
sha, and only once per plan; otherwise the marker grants nothing. `human_turns` SHALL treat a message carrying the
marker as automatic.

**Detector**: the plan entry and the sha.
**Signal**: the gate's decision log (`allow-supervisor-report`, or why it did not apply).
**Gate**: the PreToolUse decision.
**Test**: gate payloads with a temp `revive.json`; `human_turns.human_input` on synthetic records.

#### Scenario: Planned text passes once
- **GIVEN** a `report` plan entry for `local_r` planned 2 minutes ago with the sha of text T
- **WHEN** a session sends T to `local_r`, then sends T again
- **THEN** the first send is allowed, the second is decided by the normal gate

#### Scenario: Other text or other destination
- **WHEN** a session sends a text with the marker that differs from T, or sends T to another session
- **THEN** the marker exception does not apply

#### Scenario: Not the developer's input
- **GIVEN** a transcript with a user record whose text starts with the marker
- **WHEN** `human_turns.human_input` reads it
- **THEN** it returns false

### Requirement: When the reports session cannot deliver, the supervisor does

For a slot still unpublished `deliver_grace_min` minutes after its instant with no usable reports session or a failed one,
the owner's Stop hook SHALL block, at most twice per slot, until its final text contains the stored report
(`published_by: supervisor`). `REPORTDUE <slot> <reason>` SHALL wake the supervisor only when a registered session
failed, or when `reports.wake_supervisor_without_session` is on; without a usable session nothing wakes it.

**Detector**: slot age plus the lock's reports state.
**Signal**: `REPORTDUE <slot> <reason>` (see above), and the Stop block itself.
**Gate**: the owner's Stop block naming `report --show <slot> --session <owner>`.
**Test**: `wait --guard` with a fake clock; hook payloads.

#### Scenario: No reports session: nobody wakes the supervisor by default
- **GIVEN** a lock without `reports` (or with an archived one, or after a refused open), `wake_supervisor_without_session`
  false, and the 10:00 slot generated and unpublished at 10:46
- **WHEN** the owner's watcher polls on guard
- **THEN** it prints no `REPORTDUE`, and the stored report of the slot still exists

#### Scenario: No reports session, the option on: the watcher tells the supervisor
- **GIVEN** the same lock with `wake_supervisor_without_session` true
- **WHEN** the owner's watcher polls on guard
- **THEN** it prints `REPORTDUE <today>T10:00 no-session` once, and a second wait prints nothing for that slot

#### Scenario: A registered reports session that failed still wakes the supervisor
- **GIVEN** a registered reports session and the slot `giveup`
- **WHEN** the owner's watcher polls on guard
- **THEN** it prints `REPORTDUE <slot> giveup` once

#### Scenario: The supervisor's turn must contain the report
- **GIVEN** `REPORTDUE` for a slot and an owner turn whose final text is only its waiting line
- **WHEN** the owner's Stop hook runs
- **THEN** it blocks naming `report --show <slot> --session <owner>`; after a turn whose final text contains the stored
  report, the slot is `published_by` `supervisor`

### Requirement: As a last resort the developer gets one notice per report turn for the whole machine

For a slot unpublished `notify_after_min` minutes after its instant, the watchdog SHALL print `REPORTUNSEEN <key> <slot>`
and send one desktop notification for the report turn, for all supervisions together, naming how many projects have a
report he has not seen, which ones, and which of them have no reports session. It SHALL NOT send one notification per
project. The notification SHALL NOT mark the slot published.

**Detector**: slot age against `notify_after_min`, the machine's record of the last turn noticed.
**Signal**: `REPORTUNSEEN` and the desktop notification.
**Gate**: none beyond the notice: this rung only reaches the developer when no session can.
**Test**: `watchdog --notify` with a stub notifier that counts calls.

#### Scenario: Last resort
- **GIVEN** the slot still unpublished at 12:01 and the supervisor DEAD
- **WHEN** `watchdog --notify` runs twice
- **THEN** it prints `REPORTUNSEEN` and sends exactly one notification for that report turn, and the slot stays unpublished

#### Scenario: Two supervisions, one notice
- **GIVEN** two supervisions with an unpublished slot of the same turn, only one of them without a reports session
- **WHEN** `watchdog --notify` runs at 12:01 and again at 12:16
- **THEN** one notification names both projects and marks only the one without a session as such, and the next report
  turn sends one notification again

### Requirement: Session recycling does not cover the reports session

`session-recycling` has no `reports` role (its roles are `supervisor`, `questions`, `closer` and `child`), so whatever
its configuration, it SHALL NOT clear the reports session, and this change SHALL NOT switch its own full-session
handling off because recycling is on.

**Detector**: none: the reports session is outside `session-recycling`'s roles.
**Signal**: `FULL` and `REPORTFULL`, below.
**Gate**: the developer-turn Stop block, below.
**Test**: with recycling on, off or listing other roles, a full reports session still gets the `FULL` line and the block.

#### Scenario: Recycling on
- **GIVEN** recycling enabled with any valid roles
- **WHEN** the reports session is at 140 000 tokens, its first turn ended at 90 000, and the owner ends a developer turn
- **THEN** the rotation block of this change is returned all the same

### Requirement: A reports session is full only after it has grown past its first turn

The reports session SHALL be full when its context (prompt tokens of its latest assistant record) reaches `full_tokens`
and is at least `full_growth_tokens` over what it held at the end of its first turn. It SHALL NOT be full while that
first turn runs. When the first turn cannot be read, `full_tokens` alone SHALL decide.

**Detector**: the context reading of `reports.py` and the first-turn reading of `ctxread.py`.
**Signal**: `FULL` and `REPORTFULL`, below.
**Gate**: the developer-turn Stop block, below.
**Test**: synthetic transcripts with usage records and stop reasons.

#### Scenario: Born over the limit
- **GIVEN** `full_tokens` 130 000, `full_growth_tokens` 40 000 and a new reports session whose first call holds 131 000
  tokens and whose first turn ends at 145 000
- **WHEN** `report --status` or `beat` reads it, during that turn or after it
- **THEN** it is not full, and it becomes full when its context reaches 185 000

#### Scenario: First turn that cannot be read
- **GIVEN** a reports session at 131 000 tokens whose records do not say how any turn ended
- **WHEN** `report --status` reads it
- **THEN** it prints `FULL`, as `full_tokens` alone decides

### Requirement: A full reports session is rotated in a developer turn

When the reports session is full, the owner's Stop hook SHALL block once in a developer turn asking to open a new
session with the same title and register it. `beat --reports <new>` SHALL move the old id to `reports_previous`;
`titles` SHALL rename it with `previous_suffix`; it SHALL be archived only under the archive authorisation of F4b, else
one `ask-queue` item `reports-previous:<key>`.

**Detector**: the requirement above.
**Signal**: `FULL <key> <id> ctx=<n>` in `report --status`; `REPORTFULL` in `beat`.
**Gate**: the developer-turn Stop block; nothing is forced outside a developer turn.
**Test**: synthetic transcripts with usage records; `beat --reports` twice; `titles`.

#### Scenario: Full, developer turn
- **GIVEN** the reports session's latest assistant record at 140 000 prompt tokens, its first turn ended at 90 000, and a
  developer turn
- **WHEN** the owner's Stop hook runs
- **THEN** it blocks once asking for a new reports session with the same title

#### Scenario: Not a developer turn
- **GIVEN** a full reports session and an automatic owner turn
- **WHEN** the owner's Stop hook runs
- **THEN** it does not block for the rotation, and `beat` prints `REPORTFULL`

#### Scenario: Rotation keeps the old session out of the way
- **GIVEN** `reports` is `local_old`
- **WHEN** `beat --reports local_new` runs and then `titles` runs
- **THEN** `reports` is `local_new`, `reports_previous` contains `local_old`, `titles` plans `local_old` with the title
  plus « (anterior)», and the census still treats `local_old` as a helper until it is archived

### Requirement: Paused projects generate no reports and wake nobody

For a project that `project-pause status` lists, `report --ensure` SHALL write nothing, `revive` SHALL plan no report
target, the watcher SHALL print no `REPORTDUE`, the watchdog SHALL print no `NOREPORTS` or `REPORTUNSEEN` and send no
notification, and no Stop link of this capability SHALL block. Slots skipped during a pause or on a standby machine
SHALL NOT be generated later.

**Detector**: `providers.pause_of` and `providers.machine_standby`.
**Signal**: `report --status` prints `PAUSED <key>`.
**Gate**: every link of this capability returns nothing for a paused project.
**Test**: each command and hook with a stub pause state.

#### Scenario: Pause
- **GIVEN** a paused project whose lock lacks a reports session, at a slot instant
- **WHEN** the watchdog, `revive`, `wait --guard` and the owner's Stop hook run
- **THEN** no file is written, no target planned, no line printed for reports, no notification sent and no block returned

#### Scenario: Resume
- **GIVEN** the pause covered the 02:00 and 10:00 slots and was lifted at 11:00
- **WHEN** `report --ensure` runs at 11:05 and at 18:03
- **THEN** 11:05 writes nothing and 18:03 writes the 18:00 slot, whose section 6 names no skipped report

### Requirement: Fallback mode and an account without usage hold delivery, not generation

In a provider-fallback episode and while the account has no usage, generation SHALL go on and `revive` SHALL plan no
report target; after the episode only the newest slot SHALL be planned and older ones SHALL be `superseded`.

**Detector**: `providers.fallback_of` and `providers.account_has_usage`.
**Signal**: the existing `HOLD` lines of `revive`.
**Gate**: `revive`'s existing hold.
**Test**: `revive` and the watchdog with a stub fallback and usage state.

#### Scenario: Fallback episode
- **GIVEN** a fallback episode from 09:00 to 19:00
- **WHEN** the watchdog runs at 10:03 and 18:03 and `revive` runs at 19:15
- **THEN** both slots are generated, nothing is planned before 19:00, and at 19:15 only 18:00 is planned while 10:00 is
  `superseded`

### Requirement: A project adds its own sections through its override

The project override key `reports_sections` (piece `supervision`, class *declare*), an object `{"heading": <text>,
"argv": [<string>, …]}`, SHALL make `collect` run `argv` without a shell, cwd the main checkout, with a timeout of
`section_timeout_s` and an environment reduced to `PATH`, `HOME`, `LANG`, `TZ`, `SUPERVISOR_REPORT_NOW` and
`SUPERVISOR_REPORT_SLOT`, and print its stdout (UTF-8, at most `section_max_chars`) as section 7 under the heading.

**Detector**: the run's exit code, timeout and output.
**Signal**: `REPORTCMD <reason>` in `beat`; section 7 prints «La sección propia del proyecto no se pudo generar.» on failure.
**Gate**: the run is bounded by the timeout and the output cap; sections 1–6 never depend on it.
**Test**: temp git repositories with a tracked script.

#### Scenario: Tracked script
- **GIVEN** a committed `tools/report_section.py` that prints «Hoy: 3» and the key `{"heading": "Del proyecto", "argv":
  ["python3", "tools/report_section.py"]}`
- **WHEN** a slot is generated
- **THEN** the report has `## 7. Del proyecto` followed by «Hoy: 3», and the script saw `SUPERVISOR_REPORT_NOW` equal to
  the slot instant

#### Scenario: Timeout
- **GIVEN** a tracked script that sleeps past `section_timeout_s`
- **WHEN** a slot is generated
- **THEN** section 7 has the fixed failure sentence, sections 1–6 are complete, and `beat` prints `REPORTCMD timeout`

### Requirement: Only a command the repository tracks can supply a section

The key `reports_sections` SHALL count as absent when a relative element of `argv` resolves outside the repository, when
no element is a file tracked by git at the main checkout's HEAD, or when an absolute `argv[0]` is not one of `python3`,
`bash`, `sh`, `node`, `php` found on `PATH`.

**Detector**: the key's validation before any run.
**Signal**: one `REPORTCMD invalid` line in `beat`.
**Gate**: the command is not run.
**Test**: temp git repositories with untracked and escaping files.

#### Scenario: Untracked or escaping file
- **GIVEN** the key pointing to an untracked file, or to `../other/x.py`
- **WHEN** a slot is generated
- **THEN** the script does not run, there is no section 7, and `beat` prints `REPORTCMD invalid`

### Requirement: One status command says whether every slot was delivered

`supervisor-lock report --status [--session S | --all] [--json]` SHALL print per lock one of `OK <key> <slot>
by=<reports|supervisor>`, `DUE <key> <slot> attempts=<n> reason=<r>`, `MISSED <key> <slot>`, `NOREPORTS <key>`,
`FULL <key> <id> ctx=<n>` or `PAUSED <key>`, and `OFF` when the option is off; it SHALL exit 1 when any lock has a slot
unpublished past `deliver_grace_min`, a `MISSED` slot or `NOREPORTS`, and 0 otherwise.

**Detector**: `state.json` and the lock.
**Signal**: the lines.
**Gate**: the self-test's report probes fail on exit 1 in their healthy case.
**Test**: synthetic states for every line.

#### Scenario: Healthy
- **GIVEN** the newest slot published by the reports session
- **WHEN** `report --status --session <owner>` runs
- **THEN** it prints `OK <key> <slot> by=reports` and exits 0

#### Scenario: Late
- **GIVEN** the newest slot unpublished 50 minutes after its instant
- **WHEN** `report --status --all` runs
- **THEN** it prints a `DUE` line for that lock and exits 1

### Requirement: The skill text documents it without growing the core

The repository SHALL ship `global/skills/supervisa-sesiones/reference/informes.md` (role, ladder, gates, what happens
outside a developer turn, rotation, migration of a project with its own report), rows in `vigilancia.md` for every new
signal, and one entry at the top of `cambios.md`. The core `SKILL.md` SHALL NOT have more characters than on the base
branch.

**Detector**: a character count of the core and `skill-lint`.
**Signal**: the lint output.
**Gate**: the catalog validation and the unit test that compares the counts.
**Test**: grep and count.

#### Scenario: Core size
- **WHEN** the change is applied
- **THEN** the number of characters of `SKILL.md` is at most 13 746 and `skill-lint` reports ok

#### Scenario: Signals documented
- **WHEN** `grep -c` runs for each new signal name in `reference/vigilancia.md`
- **THEN** each count is at least 1, and `reference/informes.md` has a section on what happens outside a developer turn
