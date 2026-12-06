## ADDED Requirements

### Requirement: The revive task never asks the developer

The scheduled task `reanimar-supervisoras` SHALL only read the Remote Control state (`list_sessions`) and record it
for all the sessions in one call (`rc --report <id>=on|off …`). It SHALL NOT call `set_remote_control`, SHALL NOT run `rc --declined`, and SHALL
forbid any tool that asks the developer for approval.

#### Scenario: A session of a supervision is off

- **GIVEN** `remote_control_always` on and a questions session whose Remote Control is off
- **WHEN** the task runs its step 4
- **THEN** it records it with `rc --report <id>=off` and calls no tool that opens an approval dialog

### Requirement: Scheduled tasks are checked against the approval list

`validate-toolkit.py` SHALL report an ERROR (rule `scheduled-task-approval`) when a `global/scheduled-tasks/*/SKILL.md`
tells the model to call a tool listed in `scripts/approval-tools.yaml`. A mention inside a prohibition SHALL NOT be
reported.

#### Scenario: The task before this change

- **GIVEN** a scheduled task whose step says «llama a mcp__ccd_session_mgmt__set_remote_control con su `session_id`»
- **WHEN** the validator runs
- **THEN** it reports `scheduled-task-approval` naming `set_remote_control`

#### Scenario: A prohibition is not an order

- **GIVEN** a scheduled task that says «No llames nunca a mcp__ccd_session_mgmt__set_remote_control»
- **WHEN** the validator runs
- **THEN** it reports nothing for that file

### Requirement: The script decides whether a session needs a wake

`supervisor-lock rc` SHALL compute `needs_wake` from whether the session has a live CLI process, whatever `--wake`
said. A reported session (`on` or `off`) that has no live process SHALL count as lost: off at once, without
`rc_off_grace_min`, and a later `off` report SHALL NOT restart any grace. A lost session SHALL stay lost after it gets
a process again, until an `on` report. The grace SHALL apply only to a session that has a process and is off.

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
GO for the wakes granted, at most `rc_wakes_per_pass` per `rc_wake_pass_min` machine-wide, questions session first, then
the closing session, then the other children. The cap SHALL hold when several supervisors admit at the same time:
reading, deciding and writing the grants SHALL happen under one lock. A wake of a closing session or a child SHALL
NOT be granted while another supervision has a questions session waiting, noted less than three windows ago. With
memory GO and the defaults, the questions sessions SHALL have Remote Control again in less than 20 minutes from the
moment their supervisors are back. The end-of-turn block SHALL name each session at most twice within `rc_block_window_min` minutes, whatever the set it
comes in. A session left out SHALL be shown as deferred in `rc`, `sessions` and
`status`, and SHALL NOT be signalled or block the end of a turn.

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

#### Scenario: Another supervision's questions session goes first

- **GIVEN** another supervision noted a questions session waiting a moment ago, and this supervision has a questions
  session and a child without a process, memory GO
- **WHEN** this supervisor ends its turn
- **THEN** its questions session is proposed and its child is `deferred=priority`, until that note is three windows old

#### Scenario: 10 questions sessions and 19 auxiliaries after an app restart

- **GIVEN** 10 supervisions back when the app returns, each with a questions session and 19 auxiliaries in all, none
  with a process, memory GO and the defaults
- **WHEN** their watchers poll every 2 minutes
- **THEN** every questions session is on in less than 20 minutes, before the auxiliaries; with memory WAIT none is woken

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

#### Scenario: Sessions with a process need no admission

- **GIVEN** a live child reported off past the grace and memory WAIT
- **WHEN** the watcher polls
- **THEN** `RCOFF` names it

### Requirement: A revived supervisor checks Remote Control in the same turn

The wake-up text of reason `dead` SHALL tell the supervisor, when `remote_control_always` is on, to run `rc` and switch
Remote Control on for its sessions in that same turn.

#### Scenario: Dead supervisor with the option on

- **GIVEN** a dead supervisor and `remote_control_always` on
- **WHEN** `revive --json` plans it
- **THEN** its message names `supervisor-lock rc` and Remote Control
