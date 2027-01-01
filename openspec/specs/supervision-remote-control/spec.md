# supervision-remote-control Specification

## Purpose

TBD - created by archiving change revive-task-never-prompts. Update Purpose after archive.

## Requirements

### Requirement: The revive task never asks the developer

The scheduled task `reanimar-supervisoras` SHALL only read the Remote Control state (`list_sessions`) and record it
for all the sessions in one call (`rc --report <id>=on|off …`). It SHALL NOT call `set_remote_control`, SHALL NOT run `rc --declined`, and SHALL
forbid any tool that asks the developer for approval.

#### Scenario: A session of a supervision is off

- **GIVEN** `remote_control_always` on and a questions session whose Remote Control is off
- **WHEN** the task runs its step 4
- **THEN** it records it with `rc --report <id>=off` and calls no tool that opens an approval dialog

### Requirement: The account-switch task hands over what it no longer does

The scheduled task `account-switch-resume` SHALL put missing connectors in its summary as «Necesita decisión» and
SHALL NOT offer them. It SHALL NOT switch Remote Control on in any session, because the app asks the developer there: it
SHALL only read which ones still lack it. Those of a supervision are given it back by their supervisor; those of none, by the
first session in bypass permissions that starts after the switch, as `account-switch-wakes` requires («Remote Control comes back
in every session that had it»). It is no longer a limit that a session outside any supervision does not get it back.

#### Scenario: A switch with a missing connector and a session outside any supervision

- **GIVEN** an account switch with Gmail missing, a stopped session of a supervision and a session of no supervision
- **WHEN** the task runs
- **THEN** its summary says «Necesita decisión: conectar Gmail en esta cuenta», the supervision's session is named
  by its supervisor's `RCOFF`, and the other session stays in the list of `account-switch remote-check` until a session that
  is not a scheduled run gives it back

### Requirement: Scheduled tasks are checked against the approval list

`validate-toolkit.py` SHALL report an ERROR (rule `scheduled-task-approval`) for every mention, bare or as
`mcp__<server>__<tool>`, of a tool listed in `scripts/approval-tools.yaml` in a `global/scheduled-tasks/*/SKILL.md`,
except an item of a forbidden block. The check SHALL NOT depend on the wording around a mention.

#### Scenario: The task before this change

- **GIVEN** a scheduled task whose step says «llama a mcp__ccd_session_mgmt__set_remote_control con su `session_id`»
- **WHEN** the validator runs
- **THEN** it reports `scheduled-task-approval` naming `set_remote_control`

#### Scenario: Spelling variants of a name

- **GIVEN** a scheduled task that says «Llama a set\_remote\_control», «SET_REMOTE_CONTROL» or «set-remote-control»,
  outside a forbidden block, or `- SET_REMOTE_CONTROL` inside one
- **WHEN** the validator runs
- **THEN** it reports `scheduled-task-approval` for each: the text is compared without backslashes, ignoring case and
  reading `-` as `_`, and inside the block only the exact form of the list is an item

#### Scenario: Further spellings of a name

- **GIVEN** a scheduled task that writes a name with underscores stuck to it (`_set_remote_control_`,
  `__AskUserQuestion__`, `set_remote_control_`), in camel case (`setRemoteControl`), with hyphens (`ask-user-question`),
  with another dash (U+2011 and the like), with a zero-width or soft-hyphen character inside, in full-width letters,
  split over two lines next to an underscore, with a blank beside the underscore (`set_remote _control`), with an HTML
  character reference for the underscore or a letter (`&#95;`, `&lowbar;`) or with a combining accent over a letter,
  outside a forbidden block
- **WHEN** the validator runs
- **THEN** it reports `scheduled-task-approval` for each one; a name that is the head or the tail of a longer identifier
  (`my_set_remote_control_dir`, `start_session_x`) is not the name

#### Scenario: Orders that read like prohibitions

- **GIVEN** a scheduled task that says «No olvides llamar a set_remote_control», «Do not skip calling set_remote_control»
  or even «No llames nunca a set_remote_control», outside a forbidden block
- **WHEN** the validator runs
- **THEN** it reports `scheduled-task-approval` for each one

### Requirement: A scheduled task forbids tools only in a marked block

A forbidden block SHALL be the exact line `Prohibido en esta tarea (piden permiso al desarrollador en una sesión
programada):` followed by one `- <tool>` item per line up to a blank line; any other line inside it SHALL be an ERROR.
A command whose output a scheduled task follows SHALL offer a form for that task that names no listed tool.

#### Scenario: The forbidden block

- **GIVEN** a scheduled task that lists the item `- mcp__ccd_session_mgmt__set_remote_control` under the marker line
- **WHEN** the validator runs
- **THEN** it reports nothing for that file

#### Scenario: The scheduled brief of account-switch

- **GIVEN** a pending account switch with a missing connector and a stopped session
- **WHEN** the scheduled task runs `account-switch brief --scheduled` and then `mine`
- **THEN** their output names the missing connector as «Necesita decisión» and no tool of the approval list

### Requirement: The script decides whether a session needs a wake

`supervisor-lock rc` SHALL compute `needs_wake` from whether the session has a live CLI process, whatever `--wake`
said. A reported session (`on` or `off`) that has no live process SHALL count as lost: off at once, without
`rc_off_grace_min`, and a later `off` report SHALL NOT restart any grace. A lost session SHALL stay lost after it gets
a process again, until an `on` report. The grace SHALL apply only to a session that has a process and is off.

#### Scenario: A reused pid

- **GIVEN** a session whose CLI record carries a pid that exists and a `procStart` that is not that process's start
  time
- **WHEN** `rc --json` or `sessions` runs
- **THEN** the session has no live process

#### Scenario: Remote Control lost with the process

- **GIVEN** a questions session reported `on` whose process is gone, and `rc_off_grace_min` 30
- **WHEN** its supervisor's watcher polls
- **THEN** `RCOFF` names it at once and `rc` shows it `off` with `needs_wake`

#### Scenario: The task writes off after an app restart

- **GIVEN** a questions session reported `on`, its process gone, `rc_off_grace_min` 30 and memory GO
- **WHEN** the task reports it `off` and the supervisor's watcher polls
- **THEN** `RCOFF` names it at once and the end-of-turn block names it

#### Scenario: A lost session woken again

- **GIVEN** a lost questions session that its supervisor woke, with no `on` report yet
- **WHEN** the watcher polls or the supervisor ends its turn
- **THEN** it is still lost and named, and an `on` report clears it

#### Scenario: A live session reported off

- **GIVEN** a child reported `off --wake` 20 minutes ago that has a live process
- **WHEN** `rc --json` runs
- **THEN** its `needs_wake` is false

### Requirement: Wakes pass the memory admission and are paced

A session that needs a wake SHALL be proposed (`RCOFF`, end-of-turn block) only when `heavy-job memory --need` answers
GO, at most `rc_wakes_per_pass` per `rc_wake_pass_min` machine-wide, under one lock for reading, deciding and writing
the grants. A cap above what `heavy-job` can grant SHALL be clamped and said in `rc`. A session left out SHALL be shown
deferred in `rc`, `sessions` and `status` while it has no process and no `on` report, and SHALL NOT be signalled nor block a turn.

#### Scenario: Memory WAIT

- **GIVEN** three sessions without a process past the grace and `heavy-job memory` answering WAIT
- **WHEN** the watcher polls and the supervisor ends its turn
- **THEN** no `RCOFF` is emitted, the turn is not blocked, and `rc` shows each one `deferred=memory`

#### Scenario: Memory GO with a cap of one

- **GIVEN** a questions session and a child without a process, `rc_wakes_per_pass` 1 and memory GO
- **WHEN** the watcher polls
- **THEN** `RCOFF 1` names the questions session and the child is `deferred=cap`

#### Scenario: Many supervisors admit at once

- **GIVEN** 10 processes admitting distinct sessions at the same moment, `rc_wakes_per_pass` 3 and memory GO
- **WHEN** each runs the admission
- **THEN** exactly 3 wakes are granted in all, and exactly those 3 are recorded

#### Scenario: A deferred wake hours later

- **GIVEN** a questions session deferred by memory three hours ago, still without a process
- **WHEN** `rc`, `sessions` or `status` runs
- **THEN** it is still shown deferred; once it has a process, or after an `on` report, it is not

#### Scenario: A cap above what heavy-job can grant

- **GIVEN** `rc_wakes_per_pass` 40, `rc_wake_need_pct` 3 and the heavy-job reserve 15
- **WHEN** `rc` runs
- **THEN** the cap used is 28 and a `NOTE` says it was clamped; with a need no wake fits, the `NOTE` says so and an
  exit 2 of `heavy-job` is logged

#### Scenario: Sessions with a process need no admission

- **GIVEN** a live child reported off past the grace and memory WAIT
- **WHEN** the watcher polls
- **THEN** `RCOFF` names it

### Requirement: RCOFF is one signal per episode of loss

`RCOFF` SHALL name a session once per episode of loss; seeing the session recovered (on, with a process) SHALL end the
episode, so a second loss is signalled at once, within 48 hours too. An open episode SHALL be repeated at most once per
`rc_resignal_min` minutes (30; 0 never). A pass SHALL take a wake grant only for a session named in its `RCOFF` or
end-of-turn block.

#### Scenario: A second loss

- **GIVEN** a questions session lost with its process, signalled in `RCOFF`, woken, switched on and reported `on`, and
  lost again an hour later
- **WHEN** the watcher polls
- **THEN** `RCOFF` names it again at once

#### Scenario: An episode that stays open

- **GIVEN** a lost session already signalled, still without Remote Control
- **WHEN** the watcher polls again before `rc_resignal_min`, and again after it
- **THEN** the first poll says nothing and the second repeats `RCOFF`; with `rc_resignal_min` 0 neither does

#### Scenario: Quiet passes use no place of the cap

- **GIVEN** a lost session already signalled, whose grant expired, and a cap of one wake per pass
- **WHEN** the watcher polls several times without a signal due
- **THEN** no wake is granted to it, and a session that used its blocks takes no grant in the end-of-turn hook

### Requirement: Questions sessions are woken first machine-wide

Wakes SHALL go questions session first, then the closing session, then the other children. A wake of a closing
session or a child SHALL NOT be granted while another supervision has a questions session waiting, noted less than
three windows ago, nor while the supervision's own note of a pending wake is less than one window old. With memory GO
and the defaults, the questions sessions SHALL be back about 9 minutes after their supervisor's first admission pass.

#### Scenario: Another supervision's questions session goes first

- **GIVEN** another supervision noted a questions session waiting a moment ago, and this supervision has a questions
  session and a child without a process, memory GO
- **WHEN** this supervisor ends its turn
- **THEN** its questions session is proposed and its child is `deferred=priority`, until that note is three windows old

#### Scenario: The first pass of the machine

- **GIVEN** 10 supervisions admitting at the same moment for the first time, each with a questions session and a
  closing session without a process, a cap of 2 and memory GO
- **WHEN** the 10 calls run at once
- **THEN** exactly 2 wakes are granted, both questions sessions; no closing session is granted while the supervision's
  own note of a pending wake is less than one window old (`deferred=settle`), and a supervision alone on the machine
  wakes its auxiliaries from its second window on

#### Scenario: A note from the future

- **GIVEN** another supervision's note of a waiting questions session dated in the future
- **WHEN** this supervision admits a child
- **THEN** the note holds nobody back and is dropped

#### Scenario: 10 questions sessions and 19 auxiliaries after an app restart

- **GIVEN** 10 supervisions with a process again, each with a questions session and 19 auxiliaries in all, none with a
  process, memory GO and the defaults
- **WHEN** their watchers poll every 2 minutes
- **THEN** every questions session is on about 9 minutes after their first admission pass (less than 12.5 minutes from
  the supervisor having a process while that pass comes within about 3.5 minutes of it; 13 minutes when it comes 4
  minutes late), before the auxiliaries; with memory WAIT none is woken

#### Scenario: Counted from the return of the app

- **GIVEN** the same 10 supervisions, all dead when the app returns and woken by the first run of the task of the app,
  15 minutes later
- **WHEN** the admission runs with a fake clock
- **THEN** the last questions session is on about 25 minutes after the return of the app (less than 12.5 after the
  supervisors are back and their first pass came at once), and about 10 minutes when the supervisors were back at once; the figure from the return of the
  app depends on when the task of the app, every 15 minutes, wakes the supervisors that stayed dead

### Requirement: The end-of-turn block is bounded and fast

The end-of-turn block SHALL name each session at most twice within `rc_block_window_min` minutes, whatever the set it
comes in. In the hook, `sessions` and `status`, the memory query SHALL use a fresh cached verdict or wait at most 1 s,
and no answer SHALL count as UNKNOWN: no block and no proposal. `rc --report` SHALL record several sessions in one call.

#### Scenario: Memory that alternates GO and WAIT

- **GIVEN** a live child off past the grace and a questions session to wake, and memory that alternates GO and WAIT on
  six passes
- **WHEN** the supervisor ends its turn on each pass
- **THEN** each session is named by the end-of-turn block at most twice in the window (`rc_block_window_min`, 60 by
  default), and once the window has passed it may be named again

#### Scenario: A slow heavy-job in the end-of-turn hook

- **GIVEN** a questions session to wake, no fresh cached verdict and a `heavy-job` that answers after 6 s
- **WHEN** the supervisor ends its turn
- **THEN** the hook finishes in well under 4 s, does not block, and leaves no cached verdict

#### Scenario: The task reports every session in one call

- **GIVEN** three sessions of a supervision seen in `list_sessions`
- **WHEN** the task runs `rc --report <id>=on <id>=off <id>=off`
- **THEN** the three states are recorded by that one call

### Requirement: A revived supervisor checks Remote Control in the same turn

The wake-up text of reason `dead` SHALL tell the supervisor, when `remote_control_always` is on, to run `rc` and switch
Remote Control on for its sessions in that same turn.

#### Scenario: Dead supervisor with the option on

- **GIVEN** a dead supervisor and `remote_control_always` on
- **WHEN** `revive --json` plans it
- **THEN** its message names `supervisor-lock rc` and Remote Control
