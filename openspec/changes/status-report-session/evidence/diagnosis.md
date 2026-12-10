# Evidence — why «every supervised project has a reports session» was never in force

Measured on one machine on 2026-12-05, before this change was written. No project, session or account is named: the
projects are «project A», «project B»…; the only project that has a report of its own is «project A».

Labels: **FACT** read in the code or measured; **INFERENCE** follows from facts; **HYPOTHESIS** a task 0.x settles;
**UNKNOWN** nobody has observed it.

## M1 — How many live supervisions have a reports session (FACT)

`supervisor-lock list` on the machine:

| Measure | Value |
|---|---:|
| Supervision locks | 12 |
| Locks whose project is paused (`project-pause status`) | 2 |
| Locks of active projects | 10 (8 projects; one repository has 3 declared scopes) |
| Locks of active projects with any reports session | 1 (project A, project-local, see M2) |
| Locks of active projects without one | 9 (7 projects) |
| Locks of active projects flagged `SIN SESIÓN DE PREGUNTAS` by the existing detector | 1 (a subproject lock on guard) |

The lock records have no field for a reports session, so «with any reports session» was read from project A's own files,
not from the toolkit.

## M2 — What exists in project A (FACT)

- A rule file of that project, dated 2026-11-27, quotes the developer's order: a session that is always open gives three
  reports a day at fixed hours, in plain language that is easy to read, showing the objectives clearly, deterministic
  (always the same shape), and moved to a fresh session when it is full, to save tokens.
- A script of that project produces the report: six fixed sections, the same order and titles every time, written to a
  git-ignored folder as one file per slot plus a `state.json`. It has three modes besides «now»: save the slot, sleep in
  the background until the next slot (`--wait-next`), and a one-line status for the supervisor.
- The slot files exist for six consecutive slots up to today 10:00 (`state.json`: last slot today 10:00). The generator
  works.
- Its reports session runs the background «sleep until the next slot» and publishes the output when it ends.
- Its objectives section is a hand-written file of the supervisor, pasted as is. Today's 10:00 report is 10 013
  characters in 44 lines; its objectives section has 13 bullets of 209 to 2 321 characters (median 563).

## M3 — What exists in the toolkit (FACT)

- `supervisor-lock --help` (installed and in `global/scripts/`) lists no report command. `lock.py` stores `mailbox` and
  `closer` for the questions and closing sessions and nothing for a reports session.
- `global/skills/supervisa-sesiones/` (core and `reference/`) names a questions session and a closing session and no
  reports session. The `parte` of `vigilancia.md` is the supervisor's own prose status, a different thing
  (`guard_report.py` checks it at the Stop gate).
- `openspec/specs/` and `openspec/changes/` have no requirement for a reports session.
- `settings.py` DEFAULTS and `global/config/supervision.json` have no key for it.

## M4 — The questions session shows the pattern that half works (FACT)

- A supervisor opens its questions session only in a turn the developer started: the app refuses `start_session` in
  any other turn (`SKILL.md`, «Abrir sesiones y permisos»).
- When a running lock older than 10 minutes has none, `beat` prints `SIN SESIÓN DE PREGUNTAS` on stderr every beat
  (`lock.no_mailbox_hint`), naming an existing session with the right title if there is one, and the watchdog sends the
  developer one desktop notification per lock and hour (`watchdog.warn_no_mailbox`, `nomailbox_alerted_at`).
- There is no Stop gate for it and no signal in the watcher. M1 shows one active lock still without its questions
  session.

## M5 — A background waiter dies with the session's process (FACT)

The machine's own log of an account switch earlier this month: the app closed six sessions that had live background
tasks; project A's reports session was one of them and, being on no resume list, got no notice. Its «sleep until the
next slot» died with it.

## Why the order was not in force

- **FACT:** the order was given in project A and implemented there as a project rule plus a project script. Nothing in
  the toolkit carries it, so no other project gets it, and no supervisor of another project is told about it.
- **FACT:** in project A itself the order lives as text a supervisor must remember («Qué hace la supervisora en cada
  vuelta») plus a status command; nothing makes a supervisor run that command, nothing signals a missed slot to its
  watcher, and no gate stops a turn because of it.
- **INFERENCE:** this is the failure the project's working rule names — a standing order shipped as text only. A
  detector (code reading real state), a signal (a watcher line) and a gate (a Stop-hook block) are all missing.
- **INFERENCE from M4:** a detector plus a hint is not enough when the fix needs a turn the supervisor cannot get (a
  developer turn). The report must still reach the developer without that session, or the order is again void for
  every supervision that was started by another session.
- **INFERENCE from M2:** «deterministic» was met in project A (a script), but «easy to read without reading much» was
  not enforced: the objectives text is free and unbounded.
- **INFERENCE from M5:** a delivery that depends on something living inside the reports session's process is lost on
  every restart or account switch; the wake must come from outside the session.

## Unknowns carried into the design

- **UNKNOWN:** how the app renders a long message one session sends to another (in full or collapsed). Task 0.2.
- **UNKNOWN:** whether the app lets a supervisor clear (`clear_session`) a reports session that the developer, not the
  supervisor, started. Task 0.3; it matters only with `session-recycling` on.
- **UNKNOWN:** whether `start_session` succeeds in a turn the developer opened after a Stop-hook block reopened it.
  Task 0.1.

## Results of tasks 0.1–0.3 (recorded by the implementer)

These three unknowns need app tools (opening and clearing real sessions, comparing what a session shows). The
implementer works without them and with no permission to open sessions or send messages, so:

- **H1 (task 0.1) — not observed.** What is known from other sources: the app opens a new session only in a turn the
  developer started, and a refusal is not retried. The implementation does not depend on H1: the gate (D10) asks the
  supervisor to call `start_session` inside the same developer turn, before ending it, and reads the refusal from the
  transcript. Nothing in the code assumes a block-reopened turn can open sessions; if it cannot, the refusal is
  recorded and rung 2 delivers the report in the supervisor's own session.
- **H2 (task 0.2) — not observed as a screenshot; reported by the supervisor.** The receiver sees only the first line
  of a long message from another session until it is expanded. Consequence applied (D7 stays as written): the report
  that counts is the reports session's own answer, compared with the stored file, and the waking message starts with a
  line that is understandable on its own (marker, project, hour, instruction).
- **H3 (task 0.3) — inferred from a real probe of the recycling work, not tested for a developer-started session.** A
  supervisor's `clear_session` on a detached child was refused by the app («only clears this session or one this
  session started»), while a session clearing itself was accepted. Consequence applied: the reports session is never
  cleared by the supervisor. Without `session-recycling` the path is rotation (task 9.2); with it, the module must
  clear the helper by its own rule (task 9.1).
